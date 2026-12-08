"""The candidate detectors. Each one learns from normal windows and gives an error per window:
the larger, the more unusual."""

import numpy as np
import torch
from dataset import Windows
from sklearn.ensemble import IsolationForest
from torch import nn

from services.anomaly.features import CHANNELS, Normaliser, summarise

DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
# Bounds of the log variance a probabilistic network announces, as `model.py` applies them.
LOG_VARIANCE = (-6.0, 6.0)


class Detector:
    name = "detector"

    def fit(self, windows: Windows, normaliser: Normaliser) -> None:
        raise NotImplementedError

    def error(self, windows: Windows) -> np.ndarray:
        raise NotImplementedError


class RobustZ(Detector):
    """Baseline: how far the most extreme statistic is from its usual value (median and MAD)."""

    name = "robust z-score"

    def fit(self, windows: Windows, normaliser: Normaliser) -> None:
        table = summarise(windows)
        self.median = np.median(table, axis=0)
        self.mad = np.maximum(np.median(np.abs(table - self.median), axis=0) * 1.4826, 0.05)
        scores = np.abs(table - self.median) / self.mad
        self.usual = np.maximum(np.quantile(scores, 0.99, axis=0), 1e-3)

    def error(self, windows: Windows) -> np.ndarray:
        scores = np.abs(summarise(windows) - self.median) / self.mad
        return (scores / self.usual).max(axis=1)

    def export(self, scale: float) -> tuple[dict, dict[str, np.ndarray]]:
        """Its description and arrays, as `services/anomaly/model.py` reads them."""
        arrays = {"median": self.median, "spread": self.mad, "usual": self.usual}
        return {"kind": "extremes", "scale": scale}, arrays


class Forest(Detector):
    name = "isolation forest"

    def fit(self, windows: Windows, normaliser: Normaliser) -> None:
        self.model = IsolationForest(n_estimators=300, max_samples=4096, n_jobs=6, random_state=0)
        self.model.fit(summarise(windows)[:500_000])

    def error(self, windows: Windows) -> np.ndarray:
        return -self.model.score_samples(summarise(windows))


class Pca(Detector):
    """Linear reconstruction: what a few directions cannot rebuild is unusual."""

    def __init__(self, components: int = 12) -> None:
        self.components = components
        self.name = f"PCA {components}"

    def fit(self, windows: Windows, normaliser: Normaliser) -> None:
        self.normaliser = normaliser
        table = torch.from_numpy(normaliser.transform(windows)).to(DEVICE)
        self.mean = table.mean(dim=0)
        _, _, right = torch.pca_lowrank(table - self.mean, q=self.components, niter=4)
        self.basis = right

    def error(self, windows: Windows) -> np.ndarray:
        table = torch.from_numpy(self.normaliser.transform(windows)).to(DEVICE) - self.mean
        rebuilt = table @ self.basis @ self.basis.T
        steps = windows.rates.shape[2]
        residual = (table - rebuilt)[:, : len(CHANNELS) * steps]
        return residual.pow(2).mean(dim=1).cpu().numpy()


def mlp(sizes: list[int]) -> nn.Sequential:
    layers: list[nn.Module] = []
    for index, (inputs, outputs) in enumerate(zip(sizes[:-1], sizes[1:], strict=True)):
        layers.append(nn.Linear(inputs, outputs))
        if index < len(sizes) - 2:
            layers.append(nn.GELU(approximate="tanh"))
    return nn.Sequential(*layers)


class Ensemble(Detector):
    """Several detectors that see different things, each scaled by its own usual extreme.

    The members must already be fitted: the ensemble only learns their scales. `mean` asks for
    agreement between them, `max` lets any one of them raise the score.
    """

    def __init__(self, members: list[Detector], how: str = "max", name: str | None = None) -> None:
        self.members, self.how = members, how
        self.name = name or f"{how} of " + " + ".join(member.name for member in members)

    def fit(self, windows: Windows, normaliser: Normaliser) -> None:
        sample = windows.take(slice(0, 200_000))
        self.scales = [
            max(float(np.quantile(member.error(sample), 0.999)), 1e-6) for member in self.members
        ]

    def error(self, windows: Windows) -> np.ndarray:
        errors = np.stack(
            [m.error(windows) / s for m, s in zip(self.members, self.scales, strict=True)]
        )
        return errors.max(axis=0) if self.how == "max" else errors.mean(axis=0)


class Neural(Detector):
    """A small network rebuilds the window (autoencoder), or guesses its last steps from the
    previous ones (forecaster). The error of each channel is scaled by its usual value, so that no
    channel hides the others.

    A `probabilistic` network also says how sure it is of each value: a deviation then counts
    against what was to be expected there, little in a level cruise, more in a turning approach.
    """

    def __init__(
        self,
        hidden: tuple[int, ...] = (256, 128),
        latent: int = 12,
        horizon: int = 0,
        epochs: int = 30,
        top: int = 0,
        name: str | None = None,
        probabilistic: bool = False,
        batch: int = 4096,
    ) -> None:
        self.batch = batch
        self.hidden, self.latent, self.horizon = hidden, latent, horizon
        self.epochs, self.top, self.probabilistic = epochs, top, probabilistic
        kind = f"forecaster {horizon}" if horizon else f"autoencoder {latent}"
        if probabilistic:
            kind = f"probabilistic {kind}"
        self.name = name or kind + (f" top{top}" if top else "")

    def _columns(self, steps: int) -> tuple[np.ndarray, np.ndarray]:
        """Columns the network reads, and columns it must give back."""
        total = len(CHANNELS) * steps + 2
        rates = np.arange(len(CHANNELS) * steps).reshape(len(CHANNELS), steps)
        if not self.horizon:
            return np.arange(total), rates.reshape(-1)
        known = np.concatenate(
            [rates[:, : steps - self.horizon].reshape(-1), [total - 2, total - 1]]
        )
        return known, rates[:, steps - self.horizon :].reshape(-1)

    def fit(self, windows: Windows, normaliser: Normaliser) -> None:
        torch.manual_seed(0)
        self.normaliser = normaliser
        self.inputs, self.targets = self._columns(windows.rates.shape[2])
        table = torch.from_numpy(normaliser.transform(windows)).to(DEVICE)
        outputs = len(self.targets) * (2 if self.probabilistic else 1)
        sizes = [len(self.inputs), *self.hidden, self.latent, *self.hidden[::-1], outputs]
        self.network = mlp(sizes).to(DEVICE)
        optimiser = torch.optim.AdamW(self.network.parameters(), lr=2e-3, weight_decay=1e-5)
        batch = min(self.batch, len(table))
        schedule = torch.optim.lr_scheduler.OneCycleLR(
            optimiser, max_lr=3e-3, total_steps=self.epochs * (len(table) // batch)
        )
        loss_function = nn.HuberLoss(delta=1.0)
        inputs = torch.as_tensor(self.inputs, device=DEVICE)
        targets = torch.as_tensor(self.targets, device=DEVICE)
        for _ in range(self.epochs):
            order = torch.randperm(len(table), device=DEVICE)
            for start in range(0, len(table) - batch + 1, batch):
                rows = table[order[start : start + batch]]
                given = rows[:, inputs]
                # A little noise keeps an autoencoder from learning to copy its input.
                if not self.horizon:
                    given = given + 0.05 * torch.randn_like(given)
                if self.probabilistic:
                    mean, log_variance = self._announced(self.network(given))
                    squared = (mean - rows[:, targets]).pow(2)
                    loss = 0.5 * (log_variance + squared * torch.exp(-log_variance)).mean()
                else:
                    loss = loss_function(self.network(given), rows[:, targets])
                optimiser.zero_grad(set_to_none=True)
                loss.backward()
                optimiser.step()
                schedule.step()
        self.network.eval()
        sample = table[: min(len(table), 200_000)]
        self.channel_scale = self._channel_error(sample).quantile(0.99, dim=0).clamp_min(1e-4)

    @staticmethod
    def _announced(output: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        mean, log_variance = output.chunk(2, dim=1)
        return mean, log_variance.clamp(*LOG_VARIANCE)

    def _squared(self, rows: torch.Tensor) -> torch.Tensor:
        output = self.network(rows[:, self.inputs])
        if not self.probabilistic:
            return (output - rows[:, self.targets]).pow(2)
        mean, log_variance = self._announced(output)
        return (mean - rows[:, self.targets]).pow(2) * torch.exp(-log_variance)

    @torch.no_grad()
    def _channel_error(self, table: torch.Tensor) -> torch.Tensor:
        parts = []
        for start in range(0, len(table), 65_536):
            rows = table[start : start + 65_536]
            squared = self._squared(rows).reshape(len(rows), len(CHANNELS), -1)
            if self.top:
                parts.append(squared.topk(self.top, dim=2).values.mean(dim=2))
            else:
                parts.append(squared.mean(dim=2))
        return torch.cat(parts)

    def channel_error(self, windows: Windows) -> np.ndarray:
        table = torch.from_numpy(self.normaliser.transform(windows)).to(DEVICE)
        return (self._channel_error(table) / self.channel_scale).cpu().numpy()

    def error(self, windows: Windows) -> np.ndarray:
        return self.channel_error(windows).max(axis=1)

    def export(self, scale: float) -> tuple[dict, dict[str, np.ndarray]]:
        """Its description and arrays, as `services/anomaly/model.py` reads them."""
        arrays = {
            "inputs": np.asarray(self.inputs),
            "targets": np.asarray(self.targets),
            "channel_scale": self.channel_scale.cpu().numpy(),
        }
        layers = [layer for layer in self.network if isinstance(layer, nn.Linear)]
        for index, layer in enumerate(layers):
            arrays[f"weight_{index}"] = layer.weight.detach().cpu().numpy()
            arrays[f"bias_{index}"] = layer.bias.detach().cpu().numpy()
        kind = "probabilistic" if self.probabilistic else "reconstruction"
        return {"kind": kind, "top": self.top, "scale": scale}, arrays
