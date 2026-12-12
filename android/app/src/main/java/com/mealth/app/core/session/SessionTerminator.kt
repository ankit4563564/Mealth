package com.mealth.app.core.session

import com.mealth.app.core.database.LocalDatabase

/**
 * Ends the local session: forgets the tokens and destroys the encrypted local database and
 * its key, so nothing from this account remains readable on the device. Pending uploads
 * are cancelled and their staged files deleted.
 */
class SessionTerminator(
    private val store: SessionStore,
    private val database: LocalDatabase?,
    /** Other local data to destroy, e.g. staged uploads. Runs before the database is wiped. */
    private val cleanups: List<() -> Unit> = emptyList(),
) {
    fun end(reason: SignOutReason) {
        store.clear(reason)
        cleanups.forEach { cleanup -> runCatching(cleanup) }
        database?.wipe()
    }
}
