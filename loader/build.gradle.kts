import com.android.build.api.dsl.KotlinMultiplatformAndroidLibraryTarget

plugins {
    kotlin("multiplatform")
    id("com.android.kotlin.multiplatform.library") apply false
    kotlin("plugin.serialization")
    `maven-publish`
}

val enableAndroid = providers.gradleProperty("enableAndroid").orNull == "true"

if (enableAndroid) apply(plugin = "com.android.kotlin.multiplatform.library")

val generatedHost = layout.buildDirectory.dir("generated/host")

abstract class GenerateHostSource : DefaultTask() {
    @get:InputDirectory abstract val hostDirectory: DirectoryProperty
    @get:OutputDirectory abstract val outputDirectory: DirectoryProperty

    @TaskAction
    fun generate() {
        fun quoted(source: String): String =
            "\"" +
                source
                    .replace("\\", "\\\\")
                    .replace("\"", "\\\"")
                    .replace("$", "\\$")
                    .replace("\n", "\\n")
                    .replace("\r", "\\r") +
                "\""
        val chunks =
            hostDirectory
                .get()
                .file("fragments.txt")
                .asFile
                .readLines()
                .joinToString("") {
                    hostDirectory.get().file("$it.lua").asFile.readText()
                }
                .chunked(16000)
        val output = outputDirectory.get().file("BundledPopTrackerHost.kt").asFile
        output.parentFile.mkdirs()
        output.writeText(
            "package dev.nattle.packsanity.feature.packruntime.data\n" +
                "internal fun bundledPopTrackerHostSource(): String = listOf(\n" +
                chunks.joinToString(",\n") { quoted(it) } +
                "\n).joinToString(\"\")\n"
        )
    }
}

val generateHost =
    tasks.register<GenerateHostSource>("generateHost") {
        hostDirectory.set(rootProject.layout.projectDirectory.dir("lua/poptracker_host"))
        outputDirectory.set(generatedHost)
    }

kotlin {
    jvm { compilerOptions { jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_11) } }
    jvmToolchain(21)
    if (enableAndroid) {
        (this as ExtensionAware).extensions.configure<KotlinMultiplatformAndroidLibraryTarget>(
            "android"
        ) {
            namespace = "dev.nattle.packsanity.loader"
            compileSdk = 37
            minSdk = 27
            localDependencySelection { selectBuildTypeFrom.add("release") }
        }
    }
    // Keep mobile toolchains optional for JVM-only builds.
    if (providers.gradleProperty("enableIos").orNull == "true") {
        listOf(iosArm64(), iosSimulatorArm64()).forEach { target ->
            target.compilations.getByName("main") {
                for (bridge in listOf("packsanity_lua", "packsanity_python")) {
                    cinterops.create(bridge) {
                        includeDirs.allHeaders(
                            rootProject.layout.projectDirectory.dir("native/include")
                        )
                    }
                }
            }
        }
    }
    sourceSets {
        jvmMain { kotlin.srcDir("src/jniMain/kotlin") }
        if (enableAndroid) {
            getByName("androidMain") {
                kotlin.srcDir("src/jniMain/kotlin")
                // The application explicitly selects the matching native AAR.
                dependencies { compileOnly(project(":runtime-android")) }
            }
        }
        commonMain {
            kotlin.srcDir(generateHost)
            dependencies {
                api("org.jetbrains.kotlinx:kotlinx-serialization-json:1.11.0")
                api("org.jetbrains.kotlinx:kotlinx-coroutines-core:1.11.0")
            }
        }
        commonTest.dependencies {
            implementation(kotlin("test"))
            implementation("org.jetbrains.kotlinx:kotlinx-coroutines-test:1.11.0")
        }
    }
}

tasks
    .matching { it.name.startsWith("compile") && it.name.contains("Kotlin") }
    .configureEach { dependsOn(generateHost) }

tasks.withType<JavaCompile>().configureEach { options.release.set(11) }

// Keep authored-code and dependency notices with locally published binary/source artifacts.
tasks.withType<org.gradle.jvm.tasks.Jar>().configureEach {
    from(rootProject.layout.projectDirectory.file("LICENSE")) { into("META-INF") }
    from(rootProject.layout.projectDirectory.file("THIRD_PARTY_NOTICES.md")) { into("META-INF") }
}

publishing {
    repositories {
        maven {
            name = "releaseStaging"
            url = rootProject.layout.buildDirectory.dir("release/maven").get().asFile.toURI()
        }
    }
    publications.withType<org.gradle.api.publish.maven.MavenPublication>().configureEach {
        pom {
            name.set("PackSanity loader")
            description.set("Standalone PopTracker and APWorld loading contracts and runtimes")
            url.set("https://github.com/Nattle/PackSanity")
            licenses {
                license {
                    name.set("GNU General Public License v3.0 only")
                    url.set("https://www.gnu.org/licenses/gpl-3.0.html")
                    distribution.set("repo")
                }
            }
        }
    }
}
