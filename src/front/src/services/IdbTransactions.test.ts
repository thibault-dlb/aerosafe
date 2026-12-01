import "fake-indexeddb/auto";

import { IDBFactory } from "fake-indexeddb";
import { describe, expect, it } from "vitest";

import { IdbTransactions } from "./IdbTransactions";
import { ResilientTrackStore } from "./ResilientTrackStore";

/** A database with one store, whose keys are the `id` of the objects. */
async function database(): Promise<IDBDatabase> {
  const request = new IDBFactory().open("test", 1);
  request.onupgradeneeded = () => request.result.createObjectStore("things", { keyPath: "id" });
  return new Promise((resolve, reject) => {
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

/** A transaction the test drives by hand, as a browser would. */
function manual() {
  const transaction = { error: null as DOMException | null } as unknown as IDBTransaction;
  return transaction;
}

describe("IdbTransactions.finished", () => {
  it("resolves when the transaction commits", async () => {
    const db = await database();
    const transaction = db.transaction("things", "readwrite");
    transaction.objectStore("things").put({ id: 1 });

    await expect(IdbTransactions.finished(transaction)).resolves.toBeUndefined();
  });

  it("rejects with the error of the request that failed, not with a null that tells nothing", async () => {
    const db = await database();
    const transaction = db.transaction("things", "readwrite");
    transaction.objectStore("things").add({ id: 1 });
    transaction.objectStore("things").add({ id: 1 });

    await expect(IdbTransactions.finished(transaction)).rejects.toMatchObject({ name: "ConstraintError" });
  });

  it("gives a full disk reported by a request as the error the store recognises", async () => {
    const transaction = manual();
    const done = IdbTransactions.finished(transaction);
    const full = new DOMException("The quota was exceeded", "QuotaExceededError");

    // The error event of the request reaches the transaction before it aborts: its own error is still null.
    transaction.onerror?.call(transaction, { target: { error: full } } as unknown as Event);

    const failure = await done.catch((error: unknown) => error);
    expect(failure).toBe(full);
    expect(ResilientTrackStore.isFull(failure)).toBe(true);
  });

  it("gives the error the transaction aborted with", async () => {
    const transaction = manual();
    const done = IdbTransactions.finished(transaction);
    (transaction as { error: DOMException | null }).error = new DOMException("Aborted", "AbortError");

    transaction.onabort?.call(transaction, new Event("abort"));

    await expect(done).rejects.toMatchObject({ name: "AbortError" });
  });

  it("still rejects with an error when the browser gives no reason", async () => {
    const aborted = manual();
    const first = IdbTransactions.finished(aborted);
    aborted.onabort?.call(aborted, new Event("abort"));
    const failed = manual();
    const second = IdbTransactions.finished(failed);
    failed.onerror?.call(failed, { target: null } as unknown as Event);

    await expect(first).rejects.toThrow("aborted");
    await expect(second).rejects.toThrow("failed");
  });
});

describe("ResilientTrackStore.isFull", () => {
  it("recognises the DOMException of a full disk", () => {
    expect(ResilientTrackStore.isFull(new DOMException("full", "QuotaExceededError"))).toBe(true);
    expect(ResilientTrackStore.isFull(new DOMException("other", "AbortError"))).toBe(false);
  });
});
