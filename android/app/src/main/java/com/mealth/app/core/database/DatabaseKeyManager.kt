package com.mealth.app.core.database

import com.mealth.app.core.security.SecretCipher
import java.io.File
import java.security.GeneralSecurityException
import java.security.ProviderException
import java.security.SecureRandom

/**
 * Owns the SQLCipher passphrase for the local database.
 *
 * Key lifecycle
 * - Created on first use: 32 random bytes from [SecureRandom].
 * - Stored only wrapped (AES-256-GCM) by [SecretCipher], whose key lives in the Android
 *   Keystore and never leaves it. The wrapped blob is in no-backup storage, so it is not
 *   copied to cloud backups or to another device.
 * - If the Keystore key is lost or invalidated (device restore, lock-screen reset, OS
 *   bugs), unwrapping fails. The database is then undecryptable, so [passphrase] deletes
 *   it together with the wrapped key and starts fresh. That is safe because the local
 *   database is only a cache: the server is the source of truth.
 * - [destroy] runs on sign-out, removing the database and its key.
 */
class DatabaseKeyManager(
    private val cipher: SecretCipher,
    private val keyFile: File,
    private val databaseFiles: () -> List<File>,
    private val random: SecureRandom = SecureRandom(),
) {
    /** What happened the last time [passphrase] ran; exposed for diagnostics and tests. */
    @Volatile
    var lastOutcome: Outcome = Outcome.None
        private set

    enum class Outcome { None, Created, Reused, RecoveredFromInvalidKey }

    @Synchronized
    fun passphrase(): ByteArray {
        if (keyFile.exists()) {
            try {
                val passphrase = cipher.decrypt(keyFile.readBytes())
                if (passphrase.size == PASSPHRASE_BYTES) {
                    lastOutcome = Outcome.Reused
                    return passphrase
                }
            } catch (expected: GeneralSecurityException) {
                // Keystore key invalidated or blob corrupted: fall through and reset.
            } catch (expected: IllegalArgumentException) {
                // Truncated blob.
            } catch (expected: ProviderException) {
                // Some Keystore implementations report hardware failures this way.
            }
            destroy()
            return create(Outcome.RecoveredFromInvalidKey)
        }
        // A database without a key (e.g. a key file deleted by hand) cannot be opened.
        deleteDatabaseFiles()
        return create(Outcome.Created)
    }

    /** Deletes the database files and the wrapped key. */
    @Synchronized
    fun destroy() {
        deleteDatabaseFiles()
        keyFile.delete()
    }

    private fun create(outcome: Outcome): ByteArray {
        val passphrase = ByteArray(PASSPHRASE_BYTES).also(random::nextBytes)
        keyFile.parentFile?.mkdirs()
        val temporary = File(keyFile.parentFile, "${keyFile.name}.tmp")
        temporary.writeBytes(cipher.encrypt(passphrase))
        check(temporary.renameTo(keyFile)) { "could not store the database key" }
        lastOutcome = outcome
        return passphrase
    }

    private fun deleteDatabaseFiles() {
        databaseFiles().forEach { it.delete() }
    }

    companion object {
        const val PASSPHRASE_BYTES = 32
    }
}
