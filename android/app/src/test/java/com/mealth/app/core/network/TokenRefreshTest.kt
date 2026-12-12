package com.mealth.app.core.network

import com.mealth.app.core.session.SessionState
import com.mealth.app.core.session.SignOutReason
import com.mealth.app.testing.TestNetwork
import com.mealth.app.testing.errorBody
import com.mealth.app.testing.storedSession
import com.mealth.app.testing.tokenPairBody
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import okhttp3.Request
import okhttp3.mockwebserver.Dispatcher
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.RecordedRequest
import okhttp3.mockwebserver.SocketPolicy
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class TokenRefreshTest {
    @get:Rule
    val folder = TemporaryFolder()

    private val server = MockWebServer()
    private lateinit var network: TestNetwork

    @Before
    fun setUp() {
        server.start()
        network = TestNetwork(server, folder.root)
        network.store.save(storedSession(access = "old-access", refresh = "old-refresh"))
    }

    @After
    fun tearDown() = server.shutdown()

    private fun get(path: String = "/api/v1/users/me") =
        network.client.newCall(Request.Builder().url(server.url(path)).build()).execute()

    @Test
    fun `adds the bearer token, refreshes once on 401 and retries`() {
        server.enqueue(MockResponse().setResponseCode(401))
        server.enqueue(MockResponse().setBody(tokenPairBody("new-access", "new-refresh")))
        server.enqueue(MockResponse().setBody("{}"))

        get().use { assertEquals(200, it.code) }

        assertEquals("Bearer old-access", server.takeRequest().getHeader("Authorization"))
        val refresh = server.takeRequest()
        assertEquals("/api/v1/auth/token/refresh", refresh.path)
        assertNull(refresh.getHeader("Authorization"))
        assertTrue(refresh.body.readUtf8().contains("old-refresh"))
        assertEquals("Bearer new-access", server.takeRequest().getHeader("Authorization"))
        assertEquals("new-refresh", network.store.current()?.refreshToken)
    }

    @Test
    fun `concurrent 401s spend the refresh token only once`() {
        val refreshes = java.util.concurrent.atomic.AtomicInteger()
        server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse = when {
                request.path == "/api/v1/auth/token/refresh" -> {
                    refreshes.incrementAndGet()
                    MockResponse().setBody(
                        tokenPairBody("new-access", "new-refresh"),
                    ).setBodyDelay(200, TimeUnit.MILLISECONDS)
                }
                request.getHeader("Authorization") == "Bearer new-access" -> MockResponse().setBody("{}")
                else -> MockResponse().setResponseCode(401)
            }
        }
        val pool = Executors.newFixedThreadPool(CALLS)
        val start = CountDownLatch(1)
        val results = (1..CALLS).map {
            pool.submit<Int> {
                start.await()
                get().use { it.code }
            }
        }
        start.countDown()

        assertEquals(List(CALLS) { 200 }, results.map { it.get(10, TimeUnit.SECONDS) })
        assertEquals(1, refreshes.get())
        pool.shutdown()
    }

    @Test
    fun `a rejected refresh token signs out and lets the 401 through`() {
        server.enqueue(MockResponse().setResponseCode(401))
        server.enqueue(MockResponse().setResponseCode(401).setBody(errorBody("invalid_token", "Sign in again.")))

        get().use { assertEquals(401, it.code) }

        assertNull(network.store.current())
        assertEquals(SessionState.SignedOut(SignOutReason.SessionExpired), network.store.state.value)
    }

    @Test
    fun `refresh token reuse is reported as a revoked session`() {
        server.enqueue(MockResponse().setResponseCode(401))
        server.enqueue(MockResponse().setResponseCode(401).setBody(errorBody("refresh_token_reused", "Sign in again.")))

        get().close()

        assertEquals(SessionState.SignedOut(SignOutReason.SessionRevoked), network.store.state.value)
    }

    @Test
    fun `being offline during refresh keeps the session`() {
        server.enqueue(MockResponse().setResponseCode(401))
        server.enqueue(MockResponse().setSocketPolicy(SocketPolicy.DISCONNECT_AT_START))

        get().use { assertEquals(401, it.code) }

        assertEquals("old-refresh", network.store.current()?.refreshToken)
        assertTrue(network.store.state.value is SessionState.SignedIn)
    }

    @Test
    fun `public auth endpoints never carry or refresh a token`() {
        server.enqueue(MockResponse().setResponseCode(401))

        get("/api/v1/auth/otp/verify").use { assertEquals(401, it.code) }

        assertNull(server.takeRequest().getHeader("Authorization"))
        assertEquals(1, server.requestCount)
        assertEquals("old-refresh", network.store.current()?.refreshToken)
    }

    private companion object {
        const val CALLS = 6
    }
}
