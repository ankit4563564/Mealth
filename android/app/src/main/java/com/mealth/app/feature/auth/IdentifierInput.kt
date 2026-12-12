package com.mealth.app.feature.auth

/**
 * Client-side check of what a person typed, only to catch obvious mistakes early. The
 * server does the real validation and normalisation (E.164 phone numbers, email syntax).
 */
object IdentifierInput {
    private val EMAIL = Regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]{2,}$")
    private const val MIN_PHONE_DIGITS = 8
    private const val MAX_PHONE_DIGITS = 15

    fun isPlausible(raw: String): Boolean {
        val value = raw.trim()
        if (value.contains('@')) return EMAIL.matches(value) && value.length <= 254
        if (!value.all { it.isDigit() || it in " +-()." }) return false
        val digits = value.count(Char::isDigit)
        return digits in MIN_PHONE_DIGITS..MAX_PHONE_DIGITS
    }

    fun isEmail(raw: String): Boolean = raw.contains('@')
}
