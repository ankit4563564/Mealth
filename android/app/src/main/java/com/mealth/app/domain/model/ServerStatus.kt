package com.mealth.app.domain.model

/** What the Mealth service reports about itself. */
data class ServerStatus(val serviceName: String, val version: String, val apiVersion: String)
