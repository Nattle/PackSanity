plugins {
    kotlin("multiplatform")
}
kotlin {
    jvm()
    iosArm64()
    iosSimulatorArm64()
    sourceSets.commonMain.dependencies {
        implementation("dev.nattle.packsanity:loader:${providers.gradleProperty("packsanityVersion").get()}")
    }
}
tasks.register<JavaExec>("runSmoke") {
    val jvm = kotlin.jvm().compilations.getByName("main")
    classpath(jvm.output.allOutputs, jvm.runtimeDependencyFiles)
    mainClass.set("JvmSmokeKt")
    environment("PACKSANITY_NATIVE_DIR", providers.gradleProperty("packsanityNativeDir").get())
    args(providers.gradleProperty("packsanityFixtureDir").get())
}
