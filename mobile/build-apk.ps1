# Builds mandi-kaka.apk with the Android SDK tools alone: no Gradle and no downloads.
#   powershell -ExecutionPolicy Bypass -File .\build-apk.ps1
$ErrorActionPreference = "Stop"

$sdk = if ($env:ANDROID_HOME) { $env:ANDROID_HOME } else { "C:\Android" }
$tools = "$sdk\build-tools\35.0.0"
$androidJar = "$sdk\platforms\android-35\android.jar"
if (Test-Path "$sdk\jdk-21") { $env:JAVA_HOME = "$sdk\jdk-21" }
if (-not (Test-Path $androidJar)) { throw "Android platform 35 not found in $sdk." }
if (-not (Test-Path "$tools\aapt2.exe")) { throw "Android build-tools 35.0.0 not found in $sdk." }
if (-not $env:JAVA_HOME) { throw "Set JAVA_HOME to a JDK folder (17 or newer)." }

function Invoke-Tool($name, [string[]]$arguments) {
    & $name @arguments
    if ($LASTEXITCODE -ne 0) { throw "$(Split-Path $name -Leaf) failed." }
}

Push-Location $PSScriptRoot
try {
    if (Test-Path build) { Remove-Item build -Recurse -Force }
    New-Item -ItemType Directory build, build\classes, build\dex | Out-Null

    Invoke-Tool "$tools\aapt2.exe" @("compile", "--dir", "res", "-o", "build\res.zip")
    Invoke-Tool "$tools\aapt2.exe" @("link", "-I", $androidJar, "--manifest", "AndroidManifest.xml",
        "-A", "assets", "--java", "build\gen", "-o", "build\unsigned.apk", "build\res.zip")
    Invoke-Tool "$env:JAVA_HOME\bin\javac.exe" @("-encoding", "utf8", "--release", "11", "-nowarn",
        "-classpath", $androidJar, "-d", "build\classes", "build\gen\app\mandikaka\R.java",
        "src\app\mandikaka\MainActivity.java")
    $classes = @(Get-ChildItem build\classes -Recurse -Filter *.class | ForEach-Object { $_.FullName })
    Invoke-Tool "$tools\d8.bat" (@("--release", "--min-api", "26", "--lib", $androidJar, "--output", "build\dex") + $classes)
    Invoke-Tool "$env:JAVA_HOME\bin\jar.exe" @("-uf", "build\unsigned.apk", "-C", "build\dex", "classes.dex")
    Invoke-Tool "$tools\zipalign.exe" @("-f", "4", "build\unsigned.apk", "build\aligned.apk")

    # The signing key is made once. Updates must be signed with the same key.
    if (-not (Test-Path release.keystore)) {
        $password = [guid]::NewGuid().ToString("N")
        Set-Content keystore-password.txt $password -Encoding ascii -NoNewline
        Invoke-Tool "$env:JAVA_HOME\bin\keytool.exe" @("-genkeypair", "-keystore", "release.keystore",
            "-storepass:file", "keystore-password.txt", "-alias", "mandikaka", "-keyalg", "RSA",
            "-keysize", "2048", "-validity", "10000", "-dname", "CN=Mandi Kaka, C=IN")
        Write-Host "New signing key made. Back up release.keystore and keystore-password.txt."
    }
    Invoke-Tool "$tools\apksigner.bat" @("sign", "--ks", "release.keystore", "--ks-key-alias", "mandikaka",
        "--ks-pass", "file:keystore-password.txt", "--out", "mandi-kaka.apk", "build\aligned.apk")
    Remove-Item mandi-kaka.apk.idsig -ErrorAction SilentlyContinue
    Remove-Item build -Recurse -Force

    "Done: $PSScriptRoot\mandi-kaka.apk ({0:N0} KB)" -f ((Get-Item mandi-kaka.apk).Length / 1KB)
} finally {
    Pop-Location
}
