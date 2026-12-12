package com.mealth.app.core.network

import com.mealth.app.BuildConfig
import com.mealth.app.core.session.SessionStore
import com.mealth.app.core.session.SessionTerminator
import dagger.Module
import dagger.Provides
import dagger.hilt.InstallIn
import dagger.hilt.components.SingletonComponent
import java.util.concurrent.TimeUnit
import javax.inject.Qualifier
import javax.inject.Singleton
import kotlinx.serialization.json.Json
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.logging.HttpLoggingInterceptor
import retrofit2.Retrofit
import retrofit2.converter.kotlinx.serialization.asConverterFactory

/** The client without authentication, used only for token refresh. */
@Qualifier
@Retention(AnnotationRetention.BINARY)
annotation class BaseClient

@Module
@InstallIn(SingletonComponent::class)
object NetworkModule {

    @Provides
    @Singleton
    fun provideJson(): Json = Json {
        // Tolerate new server fields so older app versions keep working.
        ignoreUnknownKeys = true
        explicitNulls = false
    }

    @Provides
    @Singleton
    @BaseClient
    fun provideBaseClient(): OkHttpClient = baseClientBuilder().build()

    @Provides
    @Singleton
    fun provideTokenRefresher(
        @BaseClient client: OkHttpClient,
        json: Json,
        store: SessionStore,
        terminator: SessionTerminator,
    ): TokenRefresher = TokenRefresher(client, BuildConfig.API_BASE_URL.toHttpUrl(), json, store, terminator)

    @Provides
    @Singleton
    fun provideOkHttpClient(
        @BaseClient base: OkHttpClient,
        store: SessionStore,
        refresher: TokenRefresher,
    ): OkHttpClient = base.newBuilder()
        .addInterceptor(AuthInterceptor(store))
        .authenticator(TokenAuthenticator(refresher))
        .build()

    @Provides
    @Singleton
    fun provideRetrofit(client: OkHttpClient, json: Json): Retrofit = Retrofit.Builder()
        .baseUrl(BuildConfig.API_BASE_URL)
        .client(client)
        .addConverterFactory(json.asConverterFactory("application/json".toMediaType()))
        .build()

    fun baseClientBuilder(): OkHttpClient.Builder = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(30, TimeUnit.SECONDS)
        .writeTimeout(30, TimeUnit.SECONDS)
        .addInterceptor(ClientInfoInterceptor(BuildConfig.VERSION_NAME))
        .apply {
            if (BuildConfig.DEBUG) {
                // Basic logging only in debug builds: method, URL and status. Headers (bearer
                // tokens) and bodies (codes, medical information) are never logged.
                addInterceptor(HttpLoggingInterceptor().apply { level = HttpLoggingInterceptor.Level.BASIC })
            }
        }
}
