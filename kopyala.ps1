$src = 'C:\Users\ademu\.gemini\antigravity\scratch\pikap\dist\Pikap.exe'
$qss = 'C:\Users\ademu\.gemini\antigravity\scratch\pikap\styles.qss'
$qss_light = 'C:\Users\ademu\.gemini\antigravity\scratch\pikap\styles_light.qss'

$folders = @('C:\Users\ademu\Desktop\Pikap', 'C:\Users\ademu\OneDrive\Masaüstü\Pikap')
foreach ($f in $folders) {
    if (-not (Test-Path $f)) {
        New-Item -ItemType Directory -Force -Path $f -ErrorAction SilentlyContinue | Out-Null
    }
    if (Test-Path $f) {
        Copy-Item -Path $src -Destination (Join-Path $f 'Pikap.exe') -Force
        Copy-Item -Path $qss -Destination (Join-Path $f 'styles.qss') -Force
        if (Test-Path $qss_light) {
            Copy-Item -Path $qss_light -Destination (Join-Path $f 'styles_light.qss') -Force
        }
        $item = Get-Item (Join-Path $f 'Pikap.exe')
        Write-Output "Kopyalandi: $($item.FullName) - Boyut: $($item.Length)"
    }
}
