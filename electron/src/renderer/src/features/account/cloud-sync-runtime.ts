// Cloud sync runtime is permanently disabled in DT Voice Studio.
export async function startCloudSyncRuntime(_deps?: unknown): Promise<() => void> {
  return () => {};
}

export function CloudSyncRuntime() {
  return null;
}
