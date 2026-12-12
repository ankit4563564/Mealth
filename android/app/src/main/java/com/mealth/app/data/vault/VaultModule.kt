package com.mealth.app.data.vault

import android.content.Context
import com.mealth.app.core.database.LocalDatabase
import com.mealth.app.data.remote.MealthApi
import dagger.Module
import dagger.Provides
import dagger.hilt.InstallIn
import dagger.hilt.android.qualifiers.ApplicationContext
import dagger.hilt.components.SingletonComponent
import java.util.concurrent.TimeUnit
import javax.inject.Qualifier
import javax.inject.Singleton
import kotlinx.serialization.json.Json
import okhttp3.OkHttpClient

/**
 * The client for signed object-storage URLs. It deliberately has no auth interceptor (the
 * bearer token must never go to the storage host) and no logging (signed URLs are secrets
 * until they expire).
 */
@Qualifier
@Retention(AnnotationRetention.BINARY)
annotation class StorageClient

@Module
@InstallIn(SingletonComponent::class)
object VaultModule {
    @Provides
    @Singleton
    @StorageClient
    fun provideStorageClient(): OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(60, TimeUnit.SECONDS)
        .writeTimeout(120, TimeUnit.SECONDS)
        .followRedirects(false)
        .build()

    @Provides
    @Singleton
    fun provideUploadEngine(api: MealthApi, @StorageClient storage: OkHttpClient, json: Json): UploadEngine =
        UploadEngine(api, storage, json)

    @Provides
    @Singleton
    fun provideUploadManager(
        @ApplicationContext context: Context,
        database: LocalDatabase,
        api: MealthApi,
        json: Json,
    ): UploadManager = UploadManager(context, database, api, json)

    @Provides
    @Singleton
    fun provideVaultRepository(api: MealthApi, @StorageClient storage: OkHttpClient, json: Json): VaultRepository =
        VaultRepository(api, storage, json)
}
