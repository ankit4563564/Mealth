package com.mealth.app.core.database

import androidx.room.AutoMigration
import androidx.room.Database
import androidx.room.RoomDatabase

/**
 * The on-device database: an offline cache of server data, encrypted with SQLCipher
 * (see [LocalDatabase]). Feature milestones add their entities here and bump [version]
 * with a tested migration; exported schemas live in app/schemas.
 */
@Database(
    entities = [SyncCursorEntity::class, CachedFamilyEntity::class, PendingUploadEntity::class],
    version = 3,
    exportSchema = true,
    autoMigrations = [AutoMigration(from = 1, to = 2), AutoMigration(from = 2, to = 3)],
)
abstract class MealthDatabase : RoomDatabase() {
    abstract fun syncCursorDao(): SyncCursorDao

    abstract fun familyCacheDao(): FamilyCacheDao

    abstract fun pendingUploadDao(): PendingUploadDao

    companion object {
        /** A new file name: the M0 plaintext "mealth.db" is deleted, never migrated in place. */
        const val NAME = "mealth-secure.db"
    }
}
