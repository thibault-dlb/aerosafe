/** What the code needs to know of an IndexedDB transaction beyond what the browser gives. */
export class IdbTransactions {
  /**
   * Resolves when the transaction is committed, and rejects with the reason it was not.
   *
   * When a request fails, its error event reaches the transaction before the transaction aborts:
   * at that moment `transaction.error` is still null and the reason is the one of the request. A
   * full disk (`QuotaExceededError`) is reported that way by some browsers, so the reason of the
   * request must be the one given, or nothing would tell a full disk from a store that cannot be used.
   */
  static finished(transaction: IDBTransaction): Promise<void> {
    return new Promise((resolve, reject) => {
      transaction.oncomplete = () => resolve();
      transaction.onerror = (event) => reject(IdbTransactions.reason(event) ?? transaction.error ?? new Error("The transaction failed"));
      transaction.onabort = () => reject(transaction.error ?? new Error("The transaction was aborted"));
    });
  }

  private static reason(event: Event): DOMException | null {
    return (event.target as IDBRequest | null)?.error ?? null;
  }
}
