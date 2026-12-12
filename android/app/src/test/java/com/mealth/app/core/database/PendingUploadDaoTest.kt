package com.mealth.app.core.database

import androidx.room.Room
import androidx.test.core.app.ApplicationProvider
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** Room behaviour of the upload queue (plain SQLite here; on devices the file is SQLCipher). */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35], application = android.app.Application::class)
class PendingUploadDaoTest {
    private val database = Room.inMemoryDatabaseBuilder(
        ApplicationProvider.getApplicationContext(),
        MealthDatabase::class.java,
    ).allowMainThreadQueries().build()
    private val dao = database.pendingUploadDao()

    @After
    fun tearDown() = database.close()

    private fun upload(id: String, family: String, createdAt: Long) = PendingUploadEntity(
        id = id, familyId = family, memberId = "m", displayName = "$id.pdf", contentType = "application/pdf",
        sizeBytes = 100, sha256 = "0".repeat(64), stagedPath = "/x/$id", title = null, category = null,
        allowDuplicate = false, state = "queued", documentId = null, uploadedBytes = 0, errorCode = null,
        errorMessage = null, duplicateOf = null, createdAt = createdAt,
    )

    @Test
    fun `uploads are listed per family, newest first, and track progress and failure`() = runBlocking {
        dao.upsert(upload("a", "f1", 1))
        dao.upsert(upload("b", "f1", 2))
        dao.upsert(upload("c", "f2", 3))

        assertEquals(listOf("b", "a"), dao.observe("f1").first().map { it.id })

        dao.registered("a", "doc-1")
        dao.progress("a", "uploading", 60)
        dao.failed("b", "duplicate", "duplicate_document", null, "doc-0")
        val a = dao.get("a")!!
        assertEquals("doc-1", a.documentId)
        assertEquals(60L, a.uploadedBytes)
        assertEquals("doc-0", dao.get("b")!!.duplicateOf)

        dao.delete("a")
        assertNull(dao.get("a"))
        assertEquals(2, dao.all().size)
    }
}
