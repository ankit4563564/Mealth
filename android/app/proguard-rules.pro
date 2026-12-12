# Mealth release shrinking rules.
# Retrofit 3, OkHttp, kotlinx.serialization, Room and Hilt ship their own consumer rules.

# Keep kotlinx.serialization generated serializers for API DTOs.
-keepclassmembers @kotlinx.serialization.Serializable class com.mealth.app.** {
    *** Companion;
    kotlinx.serialization.KSerializer serializer(...);
}

# Never ship verbose logging in release builds.
-assumenosideeffects class android.util.Log {
    public static int v(...);
    public static int d(...);
    public static int i(...);
}

# SQLCipher is called from native code (JNI); keep its classes and members intact.
-keep,includedescriptorclasses class net.zetetic.database.** { *; }
-keep,includedescriptorclasses interface net.zetetic.database.** { *; }
