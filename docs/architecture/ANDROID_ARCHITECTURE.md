# Android Architecture

## Stack

| Concern | Choice | Version (catalog) |
| --- | --- | --- |
| Language | Kotlin (JVM 17 bytecode) | 2.1.21 |
| UI | Jetpack Compose, Material 3 | BOM 2025.06.01 |
| Architecture | MVVM + unidirectional data flow | — |
| DI | Hilt (KSP) | 2.56.2 |
| Navigation | Navigation Compose, type-safe `@Serializable` routes | 2.9.0 |
| Local DB | Room (KSP, exported schemas) | 2.7.2 |
| Preferences | DataStore Preferences | 1.1.7 |
| Network | Retrofit 3 + OkHttp 4 + kotlinx.serialization | 3.0.0 / 4.12.0 / 1.8.1 |
| Background | WorkManager with Hilt worker factory | 2.10.2 |
| Secrets | Android Keystore (AES-256-GCM) | platform |
| Build | AGP 8.11.1, Gradle 8.14.3, compileSdk/targetSdk 36, minSdk 26 | — |

minSdk 26 (Android 8.0) gives native `java.time`, Keystore AES-GCM and variable-font
support while covering the vast majority of active devices. Revisit against launch-market
device data.

## Layers and packages

```
com.mealth.app
├── MainActivity, MainViewModel, MealthApplication
├── core/
│   ├── common/        AppResult, AppError, dispatcher qualifiers, error → message mapping
│   ├── designsystem/  theme/ (palette, type, tokens, MealthTheme), component/
│   ├── navigation/    MealthApp (scaffold + bottom bar), MealthNavHost, TopLevelDestination
│   ├── network/       Retrofit/OkHttp setup, apiCall(), error envelope, interceptors
│   ├── database/      MealthDatabase (Room), entities/DAOs, module
│   └── security/      SecretCipher (Keystore)
├── data/
│   ├── local/         DataStore data sources
│   ├── remote/        Retrofit API interfaces + DTOs
│   ├── repository/    Repository implementations (Default*Repository)
│   └── di/            Bindings of domain interfaces to implementations
├── domain/
│   ├── model/         Plain Kotlin models used by UI and use cases
│   ├── repository/    Repository interfaces
│   └── usecase/       Single-purpose use cases
└── feature/
    ├── onboarding/  home/  family/  vault/  ask/  health/
```

Dependency rule: `feature → domain ← data`, and everything may use `core`. Features never
import `data` and never call Retrofit, Room or DataStore directly.

## Unidirectional data flow

```
User event ─▶ ViewModel ─▶ UseCase ─▶ Repository ─▶ (Room | DataStore | Retrofit)
    ▲                                                           │
    └──── Compose UI ◀── StateFlow<UiState> ◀── AppResult<T> ◀──┘
```

- Each screen has one immutable `UiState` exposed as `StateFlow`, collected with
  `collectAsStateWithLifecycle()`.
- Screens are split into a stateful route function (`NavGraphBuilder.homeScreen`) that
  obtains the ViewModel, and a stateless `HomeScreen(uiState, callbacks)` that is
  previewable and testable.
- One-off outcomes are modelled as state (e.g. `OnboardingUiState.isCompleted`) and
  consumed in a `LaunchedEffect`, not as fire-and-forget events, so they survive
  configuration changes.

## Loading and error states

- Repositories return `AppResult<T>`: `Success` or `Failure(AppError)`.
- `apiCall()` maps transport failures: timeouts → `Timeout`; I/O → `Network`; HTTP 401 →
  `Unauthorized`; 404 → `NotFound`; other HTTP errors → `Server(status, code)` where
  `code` comes from the API's error envelope; unparsable payloads → `Unknown`.
  Cancellation always propagates.
- UI maps `AppError` to plain-language strings via `AppError.messageRes()` and shows
  `ErrorNotice` with a recovery action.
- Loading is explicit in each feature's state (e.g. `ConnectionState.Checking`).

## Navigation

- Type-safe routes: `@Serializable data object HomeRoute`, etc.
- Each feature exposes `NavGraphBuilder.<feature>Screen(...)`; `MealthNavHost` composes them.
- `MainViewModel` combines the onboarding flag and the restored session; the splash screen
  stays visible until both are known. Signed out → `AuthFlow` (onboarding, sign-in, code,
  recovery); signed in without a name → profile setup; signed in → `MealthApp`, keyed by
  session ID so nothing from a previous account survives in memory.
- Bottom navigation: Home · Family · Ask · Vault · Health. Ask sits in the centre because
  conversation is the product's primary shortcut.

## Environment configuration

- `BuildConfig.API_BASE_URL` comes from Gradle properties `mealth.apiBaseUrl.<buildType>`
  (defaults in `android/gradle.properties`; override in `~/.gradle/gradle.properties` or
  with `-P`). The build fails if a URL is malformed, and release builds require `https`.
- Debug: `http://10.0.2.2:8000/` (the emulator's alias for the developer machine).
  Cleartext is allowed **only** for `10.0.2.2`, `localhost` and `127.0.0.1`, and only in
  the debug network-security config.
- Release: HTTPS only, system trust anchors only.

## Local data and security

- `allowBackup=false` and data-extraction rules exclude all app data from cloud backup and
  device transfer.
- The Room database (`mealth-secure.db`) is encrypted with **SQLCipher**: Room by itself
  does not encrypt. The passphrase is random, wrapped by `SecretCipher` (Keystore), and
  destroyed on sign-out. It caches families for offline display and sync bookkeeping. See
  [AUTHENTICATION.md](../security/AUTHENTICATION.md#local-database-encryption).
- Session tokens live in `EncryptedSessionStore` (Keystore AES-GCM, no-backup storage).
- DataStore holds only non-sensitive preferences.
- OkHttp logs only request lines in debug builds; headers (tokens) and bodies are never logged.
- `AuthInterceptor` + `TokenAuthenticator` attach tokens and refresh them once, serialised.

## WorkManager

`MealthApplication` provides a Hilt-aware `Configuration`, and the default initializer is
removed in the manifest. Planned workers: periodic sync (respecting `sync_cursors`),
document upload with retry, medication reminders (exact alarms where permitted).

## Voice (planned; see ADR-010)

On-device speech recognition through a `SpeechRecognizer`-style interface with
`sherpa-onnx` and `whisper.cpp` as candidate engines, Android `TextToSpeech` for output,
and a deterministic Kotlin command engine (intent grammar → use cases) so medication
commands work offline and without paid APIs.

## Testing

- JVM unit tests: ViewModels (fake repositories + `MainDispatcherRule`) and the network
  error mapping (`MockWebServer`).
- Instrumented smoke test: launching the app on a clean install shows onboarding.
- See [TESTING_STRATEGY.md](../testing/TESTING_STRATEGY.md).
