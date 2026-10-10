async function coordinateDatabaseRestore(sourcePath, dependencies) {
  const preflight = await dependencies.preflight();
  if (!preflight?.ready) {
    return { ok: false, reasons: Array.isArray(preflight?.reasons) ? preflight.reasons : [] };
  }

  await dependencies.stopBackend();
  let restoreResult;
  try {
    restoreResult = await dependencies.restore(sourcePath);
  } catch (error) {
    try {
      await dependencies.startBackend();
      await dependencies.checkBackendHealth();
    } catch (restartError) {
      return {
        ok: false,
        rolledBack: false,
        manualRecoveryRequired: true,
        error: error.message,
        recoveryError: restartError.message,
      };
    }
    return { ok: false, rolledBack: false, error: error.message };
  }

  try {
    await dependencies.startBackend();
    await dependencies.checkBackendHealth();
  } catch (startupError) {
    try {
      await (dependencies.stopBackendAfterFailure || dependencies.stopBackend)();
      const rollbackSidecars = await dependencies.rollback(restoreResult);
      await dependencies.startBackend();
      await dependencies.checkBackendHealth();
      const sidecars = [
        ...(restoreResult.quarantined_sidecars || []),
        ...(rollbackSidecars || []),
      ];
      try {
        await dependencies.finalize(sidecars);
      } catch (cleanupError) {
        return {
          ok: false,
          rolledBack: true,
          error: startupError.message,
          cleanupError: cleanupError.message,
          recoveryFiles: sidecars,
        };
      }
      return { ok: false, rolledBack: true, error: startupError.message };
    } catch (rollbackError) {
      return {
        ok: false,
        rolledBack: false,
        manualRecoveryRequired: true,
        error: startupError.message,
        recoveryError: rollbackError.message,
        snapshotPath: restoreResult.snapshot_path,
        recoveryFiles: restoreResult.quarantined_sidecars || [],
      };
    }
  }

  const sidecars = restoreResult.quarantined_sidecars || [];
  try {
    await dependencies.finalize(sidecars);
  } catch (cleanupError) {
    return { ok: true, rolledBack: false, cleanupError: cleanupError.message, recoveryFiles: sidecars };
  }
  return { ok: true, rolledBack: false };
}

async function chooseDatabaseBackup(dialog, parent) {
  const selection = await dialog.showOpenDialog(parent, {
    title: 'Choose a PrecutTool SQLite backup',
    properties: ['openFile'],
    filters: [{ name: 'SQLite database backup', extensions: ['sqlite', 'sqlite3', 'db'] }],
  });
  if (selection.canceled || !selection.filePaths?.length) return null;

  const confirmation = await dialog.showMessageBox(parent, {
    type: 'warning',
    title: 'Restore database backup?',
    message: 'Project data and project settings will be replaced by the selected backup.',
    detail: 'Current global settings and Local Storage will be kept. PrecutTool will first save a verified copy of the current database. Media, VEGAS projects, exports and pipeline.yaml will not be changed. If the restored database cannot start, the previous database will be restored.',
    buttons: ['Restore and restart', 'Cancel'],
    defaultId: 1,
    cancelId: 1,
  });
  return confirmation.response === 0 ? selection.filePaths[0] : null;
}

module.exports = { chooseDatabaseBackup, coordinateDatabaseRestore };
