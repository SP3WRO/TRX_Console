plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

android {
    namespace = "pl.czysty.trxremote"
    compileSdk = 35

    defaultConfig {
        applicationId = "pl.czysty.trxremote"
        minSdk = 26
        targetSdk = 35
        versionCode = 11
        versionName = "2.4.3"
    }

    // Stały klucz testowy w projekcie: APK z każdej kolejnej paczki i z Twojego Android Studio
    // instaluje się jako aktualizacja, bez odinstalowywania poprzedniej wersji.
    signingConfigs {
        // Klucz autora nie jest w repozytorium. Bez niego Gradle użyje Twojego lokalnego klucza debug.
        // The author's key is not in the repository; without it Gradle uses your local debug key.
        getByName("debug") { if (file("debug.keystore").exists()) storeFile = file("debug.keystore") }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            // Do instalacji z pliku: Build → Generate Signed APK (własny klucz)
            // albo zbuduj wersję debug: Build → Build APK(s).
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
    buildFeatures { compose = true
        buildConfig = true }
}

dependencies {
    val bom = platform("androidx.compose:compose-bom:2024.12.01")
    implementation(bom)
    implementation("androidx.core:core-ktx:1.15.0")
    implementation("androidx.activity:activity-compose:1.9.3")
    implementation("androidx.lifecycle:lifecycle-runtime-ktx:2.8.7")
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.foundation:foundation")
    implementation("androidx.compose.material3:material3")
    implementation("io.github.jaredmdobson:concentus:1.0.2")      // Opus w czystej Javie (BSD)
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
}
