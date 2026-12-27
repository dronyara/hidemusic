param([string]$Tools,[string]$Platform,[string]$Destination)
$ErrorActionPreference="Stop"
function Verify-BuildStep { if($LASTEXITCODE -ne 0){throw "Build failed $LASTEXITCODE"} }
$jar=Join-Path $Platform "android.jar"
New-Item -ItemType Directory -Force classes,dex | Out-Null
& javac -encoding UTF-8 -source 8 -target 8 -bootclasspath "$Tools\core-lambda-stubs.jar;$jar" -d classes "$PSScriptRoot\Main.java" "$PSScriptRoot\Player.java" "$PSScriptRoot\Net.java" "$PSScriptRoot\Sources.java" "$PSScriptRoot\Bridge.java"
Verify-BuildStep
& jar cf app.jar -C classes .
Verify-BuildStep
& java -cp "$Tools\lib\d8.jar" com.android.tools.r8.D8 --min-api 26 --lib $jar --output dex app.jar
Verify-BuildStep
& "$Tools\aapt2.exe" compile --dir "$PSScriptRoot\res" -o resources.zip
Verify-BuildStep
& "$Tools\aapt2.exe" link resources.zip -I $jar --manifest "$PSScriptRoot\AndroidManifest.xml" -o base.apk
Verify-BuildStep
& jar uf base.apk -C dex classes.dex
Verify-BuildStep
& "$Tools\zipalign.exe" -f 4 base.apk aligned.apk
Verify-BuildStep
if(!(Test-Path ../release.p12)){throw "No signing key"}
$env:HM_STORE_PASS=[Net.NetworkCredential]::new("",(Get-Content ../signing.dpapi | ConvertTo-SecureString)).Password
& java -jar "$Tools\lib\apksigner.jar" sign --ks ../release.p12 --ks-pass env:HM_STORE_PASS --out $Destination aligned.apk
Verify-BuildStep
& java -jar "$Tools\lib\apksigner.jar" verify --verbose $Destination
Verify-BuildStep
