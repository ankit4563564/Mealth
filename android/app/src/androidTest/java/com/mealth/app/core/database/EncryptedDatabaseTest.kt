package com.mealth.app.core.database

import android.content.Context
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.mealth.app.core.security.KeystoreSecretCipher
import java.io.File
import kotlinx.coroutines.test.runTest
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith

/**
 * Proves on a real device that the Room database is encrypted by SQLCipher with a
 * Keystore-wrapped key: the file has no plaintext SQLite header or content, data survives a
 * reopen, and wiping removes both the database and its key.
 */
@RunWith(AndroidJUnit4::class)
class EncryptedDatabaseTest {
    private val context: Context = InstrumentationRegistry.getInstrumentation().targetContext
    private val name = "encryption-test.db"
    private val keyFile = File(context.noBackupFilesDir, "encryption-test.key")

    private fun open() = LocalDatabase(
        context,
        DatabaseKeyManager(KeystoreSecretCipher(), keyFile, { LocalDatabase.databaseFiles(context, name) }),
        name,
    )

    @Before
    @After
    fun clean() {
        LocalDatabase.databaseFiles(context, name).forEach { it.delete() }
        keyFile.delete()
    }

    @Test
    fun databaseFileIsEncryptedAndReadableOnlyWithItsKey() = runTest {
        val first = open()
        first.get().familyCacheDao().replaceAll(listOf(CachedFamilyEntity("f1", "Sharma Household", "owner", 4, 0)))
        first.get().close()

        val bytes = context.getDatabasePath(name).readBytes()
        val header = bytes.copyOfRange(0, 16).decodeToString()
        assertNotEquals("SQLite format 3\u0000", header)
        assertFalse(bytes.decodeToString(throwOnInvalidSequence = false).contains("Sharma Household"))

        val reopened = open()
        assertEquals("Sharma Household", reopened.get().familyCacheDao().all().single().name)

        reopened.wipe()
        assertFalse(context.getDatabasePath(name).exists())
        assertFalse(keyFile.exists())
    }
}
