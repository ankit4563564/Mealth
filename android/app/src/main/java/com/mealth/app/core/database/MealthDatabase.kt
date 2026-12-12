package com.mealth.app.core.database

import androidx.room.Database
import androidx.room.RoomDatabase

/**
 * The on-device database. Feature milestones add their entities here and bump [version]
 * with a tested migration; exported schemas live in app/schemas.
 *
 * Encryption at rest (SQLCipher with a Keystore-wrapped passphrase) is introduced before
 * the first medical record is cached locally — see docs/security/SECURITY_AND_PRIVACY.md.
 */
@Database(
    entities = [SyncCursorEntity::class],
    version = 1,
    exportSchema = true,
)
abstract class MealthDatabase : RoomDatabase() {
    abstract fun syncCursorDao(): SyncCursorDao

    companion object {
        const val NAME = "mealth.db"
    }
}
