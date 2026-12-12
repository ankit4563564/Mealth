package com.mealth.app.core.security

/**
 * Encrypts small secrets (session tokens, the local database passphrase) with a key that
 * never leaves secure hardware. Not intended for bulk data such as documents.
 */
interface SecretCipher {
    /** Returns `iv || ciphertext || tag`. */
    fun encrypt(plaintext: ByteArray): ByteArray

    fun decrypt(payload: ByteArray): ByteArray
}
