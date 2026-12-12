package com.mealth.app.core.network

import com.mealth.app.core.session.SessionStore
import com.mealth.app.core.session.SessionTerminator
import com.mealth.app.core.session.SignOutReason
import com.mealth.app.core.session.StoredSession
import com.mealth.app.data.remote.AuthPaths
import com.mealth.app.data.remote.dto.RefreshRequestDto
import com.mealth.app.data.remote.dto.TokenPairDto
import java.io.IOException
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import okhttp3.Authenticator
import okhttp3.HttpUrl
import okhttp3.Interceptor
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import okhttp3.Route

private const val AUTHORIZATION = "Authorization"
private const val BEARER = "Bearer "

private fun Request.isPublic(): Boolean = url.encodedPath in AuthPaths.PUBLIC

/** Adds the current access token to every non-public request. */
class AuthInterceptor(private val store: SessionStore) : Interceptor {
    override fun intercept(chain: Interceptor.Chain): Response {
        val request = chain.request()
        val token = store.current()?.accessToken
        if (request.isPublic() || token == null || request.header(AUTHORIZATION) != null) {
            return chain.proceed(request)
        }
        return chain.proceed(request.newBuilder().header(AUTHORIZATION, BEARER + token).build())
    }
}

/**
 * Exchanges the refresh token for a new pair. Refresh tokens are single-use on the server
 * and reuse revokes the whole session, so refreshes are strictly serialised: concurrent
 * 401s wait here, and the ones that arrive after a successful refresh reuse its result
 * instead of spending the (now used) refresh token again.
 */
class TokenRefresher(
    private val client: OkHttpClient,
    private val baseUrl: HttpUrl,
    private val json: Json,
    private val store: SessionStore,
    private val terminator: SessionTerminator,
) {
    sealed interface Result {
        data class Refreshed(val accessToken: String) : Result

        /** The session is over (expired, revoked or reused); the user must sign in again. */
        data object SessionEnded : Result

        /** Offline or server trouble: keep the session and try again later. */
        data object Unavailable : Result
    }

    private val lock = Any()

    fun refresh(staleAccessToken: String?): Result = synchronized(lock) {
        val current = store.current() ?: return Result.SessionEnded
        if (staleAccessToken != null && current.accessToken != staleAccessToken) {
            return Result.Refreshed(current.accessToken)
        }
        val body = json.encodeToString(RefreshRequestDto.serializer(), RefreshRequestDto(current.refreshToken))
        val request = Request.Builder()
            .url(baseUrl.resolve("api/v1/auth/token/refresh")!!)
            .post(body.toRequestBody(JSON))
            .build()
        try {
            client.newCall(request).execute().use { response ->
                when {
                    response.isSuccessful -> {
                        val pair = json.decodeFromString(TokenPairDto.serializer(), response.body!!.string())
                        store.save(current.rotated(pair))
                        Result.Refreshed(pair.accessToken)
                    }
                    response.code == 401 || response.code == 400 -> {
                        val reused = response.body?.string().orEmpty().contains("refresh_token_reused")
                        terminator.end(if (reused) SignOutReason.SessionRevoked else SignOutReason.SessionExpired)
                        Result.SessionEnded
                    }
                    else -> Result.Unavailable
                }
            }
        } catch (expected: IOException) {
            Result.Unavailable
        } catch (expected: SerializationException) {
            Result.Unavailable
        }
    }

    private fun StoredSession.rotated(pair: TokenPairDto) = copy(
        accessToken = pair.accessToken,
        accessTokenExpiresAt = pair.accessTokenExpiresAt,
        refreshToken = pair.refreshToken,
        refreshTokenExpiresAt = pair.refreshTokenExpiresAt,
    )

    private companion object {
        val JSON = "application/json".toMediaType()
    }
}

/** On 401, refreshes once and retries; gives up (letting the 401 through) otherwise. */
class TokenAuthenticator(private val refresher: TokenRefresher) : Authenticator {
    override fun authenticate(route: Route?, response: Response): Request? {
        val request = response.request
        if (request.isPublic() || response.priorResponse != null) return null
        val sent = request.header(AUTHORIZATION)?.removePrefix(BEARER)
        return when (val result = refresher.refresh(sent)) {
            is TokenRefresher.Result.Refreshed ->
                request.newBuilder().header(AUTHORIZATION, BEARER + result.accessToken).build()
            TokenRefresher.Result.SessionEnded, TokenRefresher.Result.Unavailable -> null
        }
    }
}
