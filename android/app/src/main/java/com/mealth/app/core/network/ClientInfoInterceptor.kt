package com.mealth.app.core.network

import okhttp3.Interceptor
import okhttp3.Response

/** Identifies the client to the API so server logs and compatibility checks know the app version. */
class ClientInfoInterceptor(private val appVersion: String) : Interceptor {
    override fun intercept(chain: Interceptor.Chain): Response = chain.proceed(
        chain.request().newBuilder()
            .header("User-Agent", "Mealth-Android/$appVersion")
            .header("Accept", "application/json")
            .build(),
    )
}
