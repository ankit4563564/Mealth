package com.mealth.app.data.vault

import com.mealth.app.core.database.PendingUploadEntity
import com.mealth.app.testing.TestNetwork
import com.mealth.app.testing.errorBody
import com.mealth.app.testing.storedSession
import com.mealth.app.testing.testJson
import java.io.File
import kotlinx.coroutines.runBlocking
import okhttp3.OkHttpClient
import okhttp3.mockwebserver.Dispatcher
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.RecordedRequest
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class UploadEngineTest {
    @get:Rule
    val folder = TemporaryFolder()

    private val api = MockWebServer()
    private val storage = MockWebServer()
    private lateinit var engine: UploadEngine
    private val stored = mutableMapOf<String, ByteArray>()
    private val storageRequests = mutableListOf<RecordedRequest>()

    @Before
    fun setUp() {
        api.start()
        storage.start()
        storage.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                synchronized(storageRequests) { storageRequests += request }
                if (request.path!!.contains("expired")) return MockResponse().setResponseCode(403)
                stored[request.path!!] = request.body.readByteArray()
                return MockResponse().setHeader("ETag", "\"etag\"")
            }
        }
        val network = TestNetwork(api, folder.newFolder("net"))
        network.store.save(storedSession(access = "token", refresh = "refresh"))
        engine = UploadEngine(network.api, OkHttpClient(), testJson)
    }

    @After
    fun tearDown() {
        api.shutdown()
        storage.shutdown()
    }

    private fun staged(bytes: ByteArray): Pair<PendingUploadEntity, File> {
        val file = folder.newFile().apply { writeBytes(bytes) }
        return PendingUploadEntity(
            id = "11111111-2222-3333-4444-555555555555",
            familyId = "fam",
            memberId = "mem",
            displayName = "report.pdf",
            contentType = "application/pdf",
            sizeBytes = bytes.size.toLong(),
            sha256 = "a".repeat(64),
            stagedPath = file.path,
            title = null,
            category = "lab_report",
            allowDuplicate = false,
            state = "queued",
            documentId = null,
            uploadedBytes = 0,
            errorCode = null,
            errorMessage = null,
            duplicateOf = null,
            createdAt = 0,
        ) to file
    }

    private fun session(method: String, extra: String) = """
        {"document_id":"doc-1","version_id":"v-1","status":"uploading","method":"$method",
         "expires_at":"2026-12-12T10:00:00Z",$extra}
    """.trimIndent()

    private val detail = """
        {"id":"doc-1","member_id":"mem","title":"report","status":"uploaded","content_type":"application/pdf",
         "size_bytes":10,"created_at":"x","updated_at":"x","version":1,"original_filename":"report.pdf"}
    """.trimIndent()

    private fun run(upload: PendingUploadEntity, file: File, progress: MutableList<Long> = mutableListOf()) =
        runBlocking {
            var registered: String? = null
            val outcome = engine.run(upload, file, onRegistered = { registered = it }, onProgress = { progress += it })
            Triple(outcome, registered, progress)
        }

    @Test
    fun `single upload registers, sends bytes to the signed url without credentials, completes`() {
        val bytes = "%PDF-1.4 hello".toByteArray()
        val (upload, file) = staged(bytes)
        val url = storage.url("/bucket/original?X-Amz-Signature=abc")
        api.enqueue(
            MockResponse().setResponseCode(
                201,
            ).setBody(session("single", """"url":"$url","headers":{"Content-Type":"application/pdf"}""")),
        )
        api.enqueue(MockResponse().setBody(detail))

        val (outcome, registered, progress) = run(upload, file)

        assertEquals(UploadOutcome.Done("doc-1"), outcome)
        assertEquals("doc-1", registered)
        assertEquals(listOf(bytes.size.toLong()), progress)
        val register = api.takeRequest()
        assertEquals("/api/v1/families/fam/documents/uploads", register.path)
        val body = register.body.readUtf8()
        assertTrue(body.contains("\"idempotency_key\":\"android-${upload.id}\""))
        assertTrue(body.contains("\"category\":\"lab_report\""))
        assertEquals("Bearer token", register.getHeader("Authorization"))
        val put = storageRequests.single()
        assertEquals("PUT", put.method)
        assertNull("the bearer token must never reach storage", put.getHeader("Authorization"))
        assertEquals("application/pdf", put.getHeader("Content-Type"))
        assertArrayEquals(bytes, stored.values.single())
        assertEquals("/api/v1/families/fam/documents/doc-1/upload/complete", api.takeRequest().path)
    }

    @Test
    fun `multipart upload resumes, sending only the parts that are missing`() {
        val bytes = ByteArray(25) { it.toByte() }
        val (upload, file) = staged(bytes)
        val parts = (1..3).joinToString(",") { """{"number":$it,"url":"${storage.url("/part$it")}"}""" }
        api.enqueue(
            MockResponse().setBody(
                session("multipart", """"part_size":10,"part_count":3,"parts":[$parts],"uploaded_parts":[1]"""),
            ),
        )
        api.enqueue(MockResponse().setBody(detail))

        val (outcome, _, progress) = run(upload, file)

        assertEquals(UploadOutcome.Done("doc-1"), outcome)
        assertEquals(listOf("/part2", "/part3"), storageRequests.map { it.path })
        assertArrayEquals(bytes.copyOfRange(10, 20), stored["/part2"])
        assertArrayEquals(bytes.copyOfRange(20, 25), stored["/part3"])
        assertEquals(listOf(10L, 20L, 25L), progress)
    }

    @Test
    fun `an upload the server already finished is done without sending bytes`() {
        val (upload, file) = staged("x".toByteArray())
        api.enqueue(
            MockResponse().setBody(
                session("single", """"url":"${storage.url("/o")}"""").replace("\"uploading\"", "\"uploaded\""),
            ),
        )

        val (outcome) = run(upload, file)

        assertEquals(UploadOutcome.Done("doc-1"), outcome)
        assertTrue(storageRequests.isEmpty())
    }

    @Test
    fun `duplicates are reported with the existing document`() {
        val (upload, file) = staged("x".toByteArray())
        api.enqueue(
            MockResponse().setResponseCode(409).setBody(errorBody("duplicate_document", "Already there", "doc-0")),
        )

        assertEquals(UploadOutcome.Duplicate("doc-0"), run(upload, file).first)
    }

    @Test
    fun `validation failures are final, server and storage problems are retried`() {
        val (upload, file) = staged("x".toByteArray())
        api.enqueue(MockResponse().setResponseCode(413).setBody(errorBody("file_too_large", "Too large")))
        assertEquals(UploadOutcome.Rejected("file_too_large", "Too large"), run(upload, file).first)

        api.enqueue(MockResponse().setResponseCode(503))
        assertTrue(run(upload, file).first is UploadOutcome.Retry)

        api.enqueue(MockResponse().setBody(session("single", """"url":"${storage.url("/expired")}"""")))
        assertTrue(run(upload, file).first is UploadOutcome.Retry)
    }

    @Test
    fun `a staged file that changed or vanished is never sent`() {
        val (upload, file) = staged("abc".toByteArray())
        file.writeBytes("abcd".toByteArray())
        assertEquals("staged_file_missing", (run(upload, file).first as UploadOutcome.Rejected).code)
        assertEquals(0, api.requestCount)
    }

    @Test
    fun `part lengths cover the file exactly`() {
        assertEquals(10L, UploadEngine.partLength(1, 10, 25))
        assertEquals(5L, UploadEngine.partLength(3, 10, 25))
        assertEquals(0L, UploadEngine.partLength(4, 10, 25))
    }

    @Test
    fun `content types follow the server's list, guessing from the name when needed`() {
        assertEquals("application/pdf", UploadManager.normaliseType("application/pdf", "a"))
        assertEquals("image/jpeg", UploadManager.normaliseType("image/jpg", "a"))
        assertEquals("image/heic", UploadManager.normaliseType(null, "IMG_1.HEIC"))
        assertEquals("image/png", UploadManager.normaliseType("application/octet-stream", "scan.png"))
        assertNull(UploadManager.normaliseType("application/zip", "x.zip"))
        assertNull(UploadManager.normaliseType(null, "notes.docx"))
    }
}
