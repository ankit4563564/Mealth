package com.mealth.app.core.session

import android.content.Context
import com.mealth.app.core.database.LocalDatabase
import com.mealth.app.core.security.SecretCipher
import com.mealth.app.data.vault.UploadManager
import dagger.Module
import dagger.Provides
import dagger.hilt.InstallIn
import dagger.hilt.android.qualifiers.ApplicationContext
import dagger.hilt.components.SingletonComponent
import java.io.File
import javax.inject.Singleton
import kotlinx.serialization.json.Json

@Module
@InstallIn(SingletonComponent::class)
object SessionModule {
    @Provides
    @Singleton
    fun provideSessionStore(@ApplicationContext context: Context, cipher: SecretCipher, json: Json): SessionStore =
        EncryptedSessionStore(cipher, File(context.noBackupFilesDir, "mealth-session.bin"), json)

    @Provides
    @Singleton
    fun provideSessionTerminator(
        store: SessionStore,
        database: LocalDatabase,
        uploads: dagger.Lazy<UploadManager>,
    ): SessionTerminator = SessionTerminator(store, database, listOf({ uploads.get().wipe() }))
}
