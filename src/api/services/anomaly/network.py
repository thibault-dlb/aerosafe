"""A feed-forward network applied with numpy.

The models are trained with PyTorch on a graphics card (`scripts/ai/`), then exported as plain
arrays: the application needs neither PyTorch nor a pickled file, and loads no code with them.
"""

import numpy as np


class Network:
    """Dense layers with a GELU between them, as `scripts/ai/detectors.py` builds them."""

    def __init__(self, layers: list[tuple[np.ndarray, np.ndarray]]) -> None:
        if not layers:
            raise ValueError("a network needs at least one layer")
        self._layers = layers

    @classmethod
    def from_arrays(cls, arrays: dict[str, np.ndarray]) -> "Network":
        """Layers stored as `weight_0`, `bias_0`, `weight_1`, ..."""
        layers = []
        while f"weight_{len(layers)}" in arrays:
            index = len(layers)
            layers.append((arrays[f"weight_{index}"], arrays[f"bias_{index}"]))
        return cls(layers)

    @property
    def inputs(self) -> int:
        return self._layers[0][0].shape[1]

    @property
    def outputs(self) -> int:
        return self._layers[-1][0].shape[0]

    def forward(self, rows: np.ndarray) -> np.ndarray:
        values = rows.astype(np.float32)
        for index, (weight, bias) in enumerate(self._layers):
            values = values @ weight.T + bias
            if index < len(self._layers) - 1:
                values = self.gelu(values)
        return values

    @staticmethod
    def gelu(values: np.ndarray) -> np.ndarray:
        """The approximation of GELU by a hyperbolic tangent, the one used in training."""
        curve = np.sqrt(2.0 / np.pi) * (values + 0.044715 * values**3)
        return 0.5 * values * (1.0 + np.tanh(curve))
