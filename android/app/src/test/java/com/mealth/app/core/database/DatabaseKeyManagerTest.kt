package com.mealth.app.core.database

import com.mealth.app.testing.FakeCipher
import java.io.File
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class DatabaseKeyManagerTest {
    @get:Rule
    val folder = TemporaryFolder()

    private val cipher = FakeCipher()
    private val keyFile get() = File(folder.root, "keys/db.key")
    private val database get() = File(folder.root, "mealth-secure.db")
    private val wal get() = File(folder.root, "mealth-secure.db-wal")

    private fun manager() = DatabaseKeyManager(cipher, keyFile, { listOf(database, wal) })

    @Test
    fun `creates a 32 byte passphrase stored only wrapped`() {
        val manager = manager()
        val passphrase = manager.passphrase()

        assertEquals(DatabaseKeyManager.PASSPHRASE_BYTES, passphrase.size)
        assertEquals(DatabaseKeyManager.Outcome.Created, manager.lastOutcome)
        assertFalse(keyFile.readBytes().contentEquals(passphrase))
        assertArrayEquals(passphrase, cipher.decrypt(keyFile.readBytes()))
    }

    @Test
    fun `reuses the same passphrase across restarts`() {
        val first = manager().passphrase()
        val second = manager()

        assertArrayEquals(first, second.passphrase())
        assertEquals(DatabaseKeyManager.Outcome.Reused, second.lastOutcome)
    }

    @Test
    fun `an invalidated keystore key resets the database and creates a new key`() {
        val first = manager().passphrase()
        database.writeText("encrypted pages")
        wal.writeText("wal")
        cipher.invalidated = true

        val manager = manager()
        val recovered = manager.passphrase()

        assertEquals(DatabaseKeyManager.Outcome.RecoveredFromInvalidKey, manager.lastOutcome)
        assertNotEquals(first.toList(), recovered.toList())
        assertFalse(database.exists())
        assertFalse(wal.exists())
    }

    @Test
    fun `a database without its key is deleted rather than left unreadable`() {
        database.writeText("orphan")
        manager().passphrase()
        assertFalse(database.exists())
        assertTrue(keyFile.exists())
    }

    @Test
    fun `destroy removes the key and the database`() {
        val manager = manager()
        manager.passphrase()
        database.writeText("pages")

        manager.destroy()

        assertFalse(keyFile.exists())
        assertFalse(database.exists())
    }
}
