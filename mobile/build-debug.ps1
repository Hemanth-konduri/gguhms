# Keep Gradle outside cloud-synced and non-ASCII workspace paths.
param([string]$ApiUrl = 'http://10.0.2.2:8000/api/v1', [switch]$HostedPilot, [string]$FirebaseClient)
if ($HostedPilot) {
    if ($PSBoundParameters.ContainsKey('ApiUrl')) { throw 'Choose either HostedPilot or ApiUrl.' }
    $ApiUrl = 'https://ggu-hostels.onrender.com/api/v1'
}
$ErrorActionPreference = 'Stop'
$base = [IO.Path]::GetFullPath([IO.Path]::GetTempPath())
$folder = 'ggu-' + [guid]::NewGuid().ToString('N')
$defines = @()
if ($FirebaseClient) {
    $client = Get-Content -LiteralPath $FirebaseClient -Raw | ConvertFrom-Json
    foreach ($key in 'FCM_API_KEY','FCM_APP_ID','FCM_SENDER_ID','FCM_PROJECT_ID') {
        if (!$client.$key) { throw "Missing Firebase client option $key" }
        $defines += "--dart-define=$key=$($client.$key)"
    }
}
$stage = Join-Path $base $folder
$target = Join-Path $PSScriptRoot 'build/app/outputs/flutter-apk'
New-Item -Path $stage -ItemType Directory -ErrorAction Stop | Out-Null
Push-Location $stage
try {
    foreach ($item in 'assets','lib','pubspec.yaml','pubspec.lock','.metadata') {
        Copy-Item -LiteralPath (Join-Path $PSScriptRoot $item) -Destination $stage -Recurse
    }
    # Copy only build inputs. Exclude cached output, local paths and signing credentials.
    foreach ($item in 'android/app/src','android/gradle','android/gradle.properties',
              'android/build.gradle.kts','android/settings.gradle.kts','android/app/build.gradle.kts',
              'android/gradlew','android/gradlew.bat') {
        $source = Join-Path $PSScriptRoot $item
        if (Test-Path -LiteralPath $source) {
            $dest = Join-Path $stage $item
            New-Item -ItemType Directory -Path (Split-Path $dest) -Force | Out-Null
            Copy-Item -LiteralPath $source -Destination $dest -Recurse
        }
    }
    flutter pub get --enforce-lockfile
    if ($LASTEXITCODE) { throw 'Could not resolve the locked packages.' }
    flutter build apk --debug --no-pub "--dart-define=API_URL=$ApiUrl" @defines
    if ($LASTEXITCODE) { throw 'APK build failed.' }
    New-Item -ItemType Directory -Force -Path $target | Out-Null
    $filename = if ($HostedPilot) { 'ggu-hostels-pilot.apk' } else { 'app-debug.apk' }
    $artifact = Join-Path $target $filename
    Copy-Item -LiteralPath 'build/app/outputs/flutter-apk/app-debug.apk' -Destination $artifact
    Get-Item -LiteralPath $artifact
} finally {
    Pop-Location
    $actual = (Resolve-Path -LiteralPath $stage).Path
    if ($actual -eq (Join-Path $base $folder) -and !(Get-Item -LiteralPath $stage).LinkType) {
        Remove-Item -LiteralPath $actual -Recurse -Force
    }
}
