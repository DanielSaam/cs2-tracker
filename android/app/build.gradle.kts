plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.compose)
    alias(libs.plugins.kotlin.serialization)
}

android {
    namespace = "de.cs2tracker.app"
    compileSdk {
        version = release(37) { minorApiLevel = 2 }   // Compose 1.13 verlangt mindestens 37.1
    }

    defaultConfig {
        applicationId = "de.cs2tracker.app"
        minSdk = 26
        targetSdk = 37          // Handy des Nutzers: Android 17 (Berechtigung fürs lokale Netz, docs/android.md)
        versionCode = 5
        versionName = "0.3.0"   // eigene Version der App, unabhängig von APP_VERSION des PC-Programms
    }

    buildTypes {
        release {
            isMinifyEnabled = false
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    buildFeatures {
        compose = true
    }
    testOptions {
        unitTests.isReturnDefaultValues = true
    }
}

dependencies {
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.activity.compose)
    implementation(libs.androidx.lifecycle.viewmodel.compose)
    implementation(libs.androidx.lifecycle.runtime.compose)
    implementation(platform(libs.compose.bom))
    implementation(libs.compose.ui)
    implementation(libs.compose.ui.tooling.preview)
    implementation(libs.compose.material3)
    implementation(libs.okhttp)
    implementation(libs.kotlinx.serialization.json)
    implementation(libs.zxing.embedded)
    implementation(libs.work.runtime)        // Benachrichtigung bei neuen Matches (UpdateWorker)
    implementation(libs.glance.appwidget)    // Widget auf dem Startbildschirm
    implementation(libs.media3.exoplayer)    // Clips abspielen
    implementation(libs.media3.ui)
    debugImplementation(libs.compose.ui.tooling)

    testImplementation(libs.junit)
    testImplementation(libs.okhttp.mockwebserver)
}
