package com.mealth.app.core.database

import android.content.Context
import androidx.room.Room
import java.io.File
import net.zetetic.database.sqlcipher.SupportOpenHelperFactory

/**
 * Opens the encrypted Room database on demand and can wipe it.
 *
 * Room does not encrypt anything by itself: encryption comes from SQLCipher, plugged in
 * as Room's SQLite implementation through [SupportOpenHelperFactory] with a passphrase
 * from [DatabaseKeyManager]. Every page of the file, including its header, is encrypted
 * (AES-256, per-page HMAC).
 */
class LocalDatabase(
    private val context: Context,
    private val keyManager: DatabaseKeyManager,
    private val name: String = MealthDatabase.NAME,
) {
    private var database: MealthDatabase? = null

    @Synchronized
    fun get(): MealthDatabase = database ?: open().also { database = it }

    /** Closes and deletes the database and its key (sign-out, account switch). */
    @Synchronized
    fun wipe() {
        database?.close()
        database = null
        keyManager.destroy()
    }

    private fun open(): MealthDatabase {
        System.loadLibrary("sqlcipher")
        deleteLegacyPlaintextDatabase(context)
        val factory = SupportOpenHelperFactory(keyManager.passphrase())
        return Room.databaseBuilder(context, MealthDatabase::class.java, name)
            .openHelperFactory(factory)
            .build()
    }

    companion object {
        /** M0 created an unencrypted "mealth.db" holding only sync bookkeeping. */
        private const val LEGACY_PLAINTEXT_NAME = "mealth.db"

        fun databaseFiles(context: Context, name: String = MealthDatabase.NAME): List<File> {
            val main = context.getDatabasePath(name)
            return listOf(main, File("${main.path}-wal"), File("${main.path}-shm"), File("${main.path}-journal"))
        }

        private fun deleteLegacyPlaintextDatabase(context: Context) {
            databaseFiles(context, LEGACY_PLAINTEXT_NAME).forEach { it.delete() }
        }
    }
}
