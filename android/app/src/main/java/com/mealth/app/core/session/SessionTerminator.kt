package com.mealth.app.core.session

import com.mealth.app.core.database.LocalDatabase

/**
 * Ends the local session: forgets the tokens and destroys the encrypted local database and
 * its key, so nothing from this account remains readable on the device.
 */
class SessionTerminator(private val store: SessionStore, private val database: LocalDatabase?) {
    fun end(reason: SignOutReason) {
        store.clear(reason)
        database?.wipe()
    }
}
