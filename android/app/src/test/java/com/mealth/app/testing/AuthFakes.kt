package com.mealth.app.testing

import com.mealth.app.core.network.AuthInterceptor
import com.mealth.app.core.network.TokenAuthenticator
import com.mealth.app.core.network.TokenRefresher
import com.mealth.app.core.security.SecretCipher
import com.mealth.app.core.session.EncryptedSessionStore
import com.mealth.app.core.session.SessionTerminator
import com.mealth.app.core.session.StoredSession
import com.mealth.app.data.remote.MealthApi
import java.io.File
import java.security.GeneralSecurityException
import kotlinx.serialization.json.Json
import okhttp3.HttpUrl
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.mockwebserver.MockWebServer
import retrofit2.Retrofit
import retrofit2.converter.kotlinx.serialization.asConverterFactory

/**
 * Stands in for the Keystore-backed cipher on the JVM: a reversible transform with an
 * authentication marker, and a switch that simulates an invalidated Keystore key.
 */
class FakeCipher : SecretCipher {
    var invalidated = false

    override fun encrypt(plaintext: ByteArray): ByteArray = MARKER + plaintext.map { (it.toInt() xor 0x5A).toByte() }

    override fun decrypt(payload: ByteArray): ByteArray {
        if (invalidated) throw GeneralSecurityException("key permanently invalidated")
        if (payload.size < MARKER.size || !payload.copyOfRange(0, MARKER.size).contentEquals(MARKER)) {
            throw GeneralSecurityException("tag mismatch")
        }
        return payload.copyOfRange(MARKER.size, payload.size).map { (it.toInt() xor 0x5A).toByte() }.toByteArray()
    }

    private companion object {
        val MARKER = byteArrayOf(0x4D, 0x45, 0x41, 0x4C)
    }
}

val testJson = Json {
    ignoreUnknownKeys = true
    explicitNulls = false
}

fun storedSession(access: String = "access-1", refresh: String = "refresh-1") = StoredSession(
    userId = "user-1",
    sessionId = "session-1",
    accessToken = access,
    accessTokenExpiresAt = "2026-12-12T10:15:00Z",
    refreshToken = refresh,
    refreshTokenExpiresAt = "2027-01-11T10:00:00Z",
)

/** The production networking stack (interceptor, authenticator, refresher) against [server]. */
class TestNetwork(baseUrl: HttpUrl, directory: File) {
    constructor(server: MockWebServer, directory: File) : this(server.url("/"), directory)

    val cipher = FakeCipher()
    val store = EncryptedSessionStore(cipher, File(directory, "session.bin"), testJson)
    val terminator = SessionTerminator(store, database = null)
    private val base = OkHttpClient.Builder().build()
    val refresher = TokenRefresher(base, baseUrl, testJson, store, terminator)
    val client: OkHttpClient = base.newBuilder()
        .addInterceptor(AuthInterceptor(store))
        .authenticator(TokenAuthenticator(refresher))
        .build()
    val api: MealthApi = Retrofit.Builder()
        .baseUrl(baseUrl)
        .client(client)
        .addConverterFactory(testJson.asConverterFactory("application/json".toMediaType()))
        .build()
        .create(MealthApi::class.java)
}

fun errorBody(code: String, message: String, detail: String? = null): String {
    val details = detail?.let { """[{"message":"$it"}]""" } ?: "[]"
    return """{"error":{"code":"$code","message":"$message","details":$details}}"""
}

fun tokenPairBody(access: String, refresh: String) =
    """{"access_token":"$access","access_token_expires_at":"2026-12-12T10:30:00Z",""" +
        """"refresh_token":"$refresh","refresh_token_expires_at":"2027-01-11T10:00:00Z","session_id":"session-1"}"""
