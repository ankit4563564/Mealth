package com.mealth.app.core.network

import com.mealth.app.core.common.AppError
import com.mealth.app.core.common.AppResult
import com.mealth.app.data.remote.MealthApi
import com.mealth.app.data.remote.dto.ApiHealthDto
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.test.runTest
import kotlinx.serialization.json.Json
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.SocketPolicy
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Before
import org.junit.Test
import retrofit2.Retrofit
import retrofit2.converter.kotlinx.serialization.asConverterFactory

class ApiCallTest {
    private val server = MockWebServer()
    private val json = Json {
        ignoreUnknownKeys = true
        explicitNulls = false
    }
    private lateinit var api: MealthApi

    @Before
    fun setUp() {
        server.start()
        api = Retrofit.Builder()
            .baseUrl(server.url("/"))
            .client(OkHttpClient.Builder().readTimeout(1, TimeUnit.SECONDS).build())
            .addConverterFactory(json.asConverterFactory("application/json".toMediaType()))
            .build()
            .create(MealthApi::class.java)
    }

    @After
    fun tearDown() = server.shutdown()

    @Test
    fun `success is parsed and unknown fields are ignored`() = runTest {
        server.enqueue(
            MockResponse().setBody(
                """{"status":"ok","service":"Mealth API","version":"0.1.0","api_version":"v1","new_field":1}""",
            ),
        )
        val result = apiCall(json) { api.getHealth() }
        assertEquals(AppResult.Success(ApiHealthDto("ok", "Mealth API", "0.1.0", "v1")), result)
        assertEquals("/api/v1/health", server.takeRequest().path)
    }

    @Test
    fun `server error envelope code is preserved`() = runTest {
        server.enqueue(
            MockResponse().setResponseCode(503).setBody(
                """{"error":{"code":"service_unavailable","message":"x","details":[],"request_id":"r1"}}""",
            ),
        )
        assertEquals(
            AppResult.Failure(AppError.Server(httpStatus = 503, code = "service_unavailable", message = "x")),
            apiCall(json) { api.getHealth() },
        )
    }

    @Test
    fun `non-envelope error bodies still map to a server error`() = runTest {
        server.enqueue(MockResponse().setResponseCode(502).setBody("<html>Bad gateway</html>"))
        assertEquals(
            AppResult.Failure(AppError.Server(httpStatus = 502, code = null)),
            apiCall(json) { api.getHealth() },
        )
    }

    @Test
    fun `401 and 404 map to dedicated errors`() = runTest {
        server.enqueue(MockResponse().setResponseCode(401))
        server.enqueue(MockResponse().setResponseCode(404))
        assertEquals(AppResult.Failure(AppError.Unauthorized), apiCall(json) { api.getHealth() })
        assertEquals(AppResult.Failure(AppError.NotFound), apiCall(json) { api.getHealth() })
    }

    @Test
    fun `malformed success body maps to unknown`() = runTest {
        server.enqueue(MockResponse().setBody("""{"unexpected":true}"""))
        assertEquals(AppResult.Failure(AppError.Unknown), apiCall(json) { api.getHealth() })
    }

    @Test
    fun `slow responses map to timeout`() = runTest {
        server.enqueue(MockResponse().setSocketPolicy(SocketPolicy.NO_RESPONSE))
        assertEquals(AppResult.Failure(AppError.Timeout), apiCall(json) { api.getHealth() })
    }

    @Test
    fun `unreachable server maps to network`() = runTest {
        // Port 1 is reserved and nothing listens on it, so the connection is refused.
        val unreachable = Retrofit.Builder()
            .baseUrl("http://127.0.0.1:1/")
            .addConverterFactory(json.asConverterFactory("application/json".toMediaType()))
            .build()
            .create(MealthApi::class.java)
        assertEquals(AppResult.Failure(AppError.Network), apiCall(json) { unreachable.getHealth() })
    }
}
