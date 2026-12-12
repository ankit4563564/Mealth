package com.mealth.app.core.session

import com.mealth.app.testing.FakeCipher
import com.mealth.app.testing.storedSession
import com.mealth.app.testing.testJson
import java.io.File
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class EncryptedSessionStoreTest {
    @get:Rule
    val folder = TemporaryFolder()

    private val cipher = FakeCipher()
    private val file get() = File(folder.root, "session.bin")

    @Test
    fun `a saved session is restored by a new store and never written in plaintext`() {
        EncryptedSessionStore(cipher, file, testJson).save(storedSession())

        val raw = file.readBytes().decodeToString()
        assertFalse(raw.contains("access-1"))
        assertFalse(raw.contains("refresh-1"))

        val restored = EncryptedSessionStore(cipher, file, testJson)
        assertEquals(storedSession(), restored.current())
        assertEquals(SessionState.SignedIn("user-1", "session-1"), restored.state.value)
    }

    @Test
    fun `an undecryptable session file is deleted and reported`() {
        EncryptedSessionStore(cipher, file, testJson).save(storedSession())
        cipher.invalidated = true

        val restored = EncryptedSessionStore(cipher, file, testJson)

        assertNull(restored.current())
        assertEquals(SessionState.SignedOut(SignOutReason.StorageUnavailable), restored.state.value)
        assertFalse(file.exists())
    }

    @Test
    fun `clear removes the tokens and records why`() {
        val store = EncryptedSessionStore(cipher, file, testJson)
        store.save(storedSession())

        SessionTerminator(store, database = null).end(SignOutReason.UserSignedOut)

        assertNull(store.current())
        assertFalse(file.exists())
        assertEquals(SessionState.SignedOut(SignOutReason.UserSignedOut), store.state.value)
    }

    @Test
    fun `toString never reveals tokens`() {
        val text = storedSession().toString()
        assertFalse(text.contains("access-1"))
        assertFalse(text.contains("refresh-1"))
    }
}
