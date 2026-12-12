package com.mealth.app.core.session

import com.mealth.app.core.security.SecretCipher
import java.io.File
import java.security.GeneralSecurityException
import java.security.ProviderException
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.serialization.Serializable
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json

/** Tokens for the signed-in device session. Never logged; persisted only encrypted. */
@Serializable
data class StoredSession(
    val userId: String,
    val sessionId: String,
    val accessToken: String,
    val accessTokenExpiresAt: String,
    val refreshToken: String,
    val refreshTokenExpiresAt: String,
) {
    override fun toString(): String = "StoredSession(userId=$userId, sessionId=$sessionId, tokens=<redacted>)"
}

/** Why the app is signed out, so the UI can explain it. */
enum class SignOutReason { None, UserSignedOut, SessionExpired, SessionRevoked, StorageUnavailable }

sealed interface SessionState {
    data class SignedOut(val reason: SignOutReason = SignOutReason.None) : SessionState
    data class SignedIn(val userId: String, val sessionId: String) : SessionState
}

interface SessionStore {
    val state: StateFlow<SessionState>

    fun current(): StoredSession?

    fun save(session: StoredSession)

    fun clear(reason: SignOutReason)
}

/**
 * Keeps the session in one file, encrypted with [SecretCipher] (Android Keystore,
 * AES-256-GCM) in no-backup storage. A file that cannot be decrypted (Keystore key
 * invalidated, corruption) is deleted and the user is asked to sign in again.
 */
class EncryptedSessionStore(private val cipher: SecretCipher, private val file: File, private val json: Json) :
    SessionStore {

    private var cached: StoredSession? = null
    private val mutableState = MutableStateFlow<SessionState>(SessionState.SignedOut())
    override val state: StateFlow<SessionState> = mutableState.asStateFlow()

    init {
        restore()
    }

    @Synchronized
    override fun current(): StoredSession? = cached

    @Synchronized
    override fun save(session: StoredSession) {
        val payload = cipher.encrypt(json.encodeToString(StoredSession.serializer(), session).encodeToByteArray())
        file.parentFile?.mkdirs()
        val temporary = File(file.parentFile, "${file.name}.tmp")
        temporary.writeBytes(payload)
        check(temporary.renameTo(file)) { "could not store the session" }
        cached = session
        mutableState.value = SessionState.SignedIn(session.userId, session.sessionId)
    }

    @Synchronized
    override fun clear(reason: SignOutReason) {
        file.delete()
        cached = null
        mutableState.value = SessionState.SignedOut(reason)
    }

    @Synchronized
    private fun restore() {
        if (!file.exists()) return
        val restored = try {
            json.decodeFromString(StoredSession.serializer(), cipher.decrypt(file.readBytes()).decodeToString())
        } catch (expected: GeneralSecurityException) {
            null
        } catch (expected: ProviderException) {
            null
        } catch (expected: SerializationException) {
            null
        } catch (expected: IllegalArgumentException) {
            null
        }
        if (restored == null) {
            clear(SignOutReason.StorageUnavailable)
        } else {
            cached = restored
            mutableState.value = SessionState.SignedIn(restored.userId, restored.sessionId)
        }
    }
}
