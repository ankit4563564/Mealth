package com.mealth.app.core.database

import android.content.Context
import com.mealth.app.core.security.SecretCipher
import dagger.Module
import dagger.Provides
import dagger.hilt.InstallIn
import dagger.hilt.android.qualifiers.ApplicationContext
import dagger.hilt.components.SingletonComponent
import java.io.File
import javax.inject.Singleton

@Module
@InstallIn(SingletonComponent::class)
object DatabaseModule {
    @Provides
    @Singleton
    fun provideDatabaseKeyManager(@ApplicationContext context: Context, cipher: SecretCipher): DatabaseKeyManager =
        DatabaseKeyManager(
            cipher = cipher,
            // No-backup storage: the wrapped key must never reach a backup or another device.
            keyFile = File(context.noBackupFilesDir, "mealth-db.key"),
            databaseFiles = { LocalDatabase.databaseFiles(context) },
        )

    @Provides
    @Singleton
    fun provideLocalDatabase(@ApplicationContext context: Context, keyManager: DatabaseKeyManager): LocalDatabase =
        LocalDatabase(context, keyManager)
}
