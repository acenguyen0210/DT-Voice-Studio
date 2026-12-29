// Diagnostics-only build metadata. Telemetry and remote ingest are disabled in DT Voice Studio.
import { mkdirSync, writeFileSync } from 'node:fs';
import { dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

export function generatedSupermetryConfig(_env = process.env) {
  return { diagnostics: { sessionPings: false } };
}

export function writeSupermetryConfig(
  env = process.env,
  path = new URL('./supermetry-app.generated.json', import.meta.url),
) {
  const config = generatedSupermetryConfig(env);
  const target = path instanceof URL ? fileURLToPath(path) : path;
  mkdirSync(dirname(target), { recursive: true });
  writeFileSync(target, JSON.stringify(config) + '\n', { mode: 0o600 });
  return config;
}
