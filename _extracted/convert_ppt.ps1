$SRC = "C:\Users\FORTUNE W.MARVELLOUS\Documents\Personal\Past questions\Adventist_Heritage"
$OUT = Join-Path $SRC "_extracted"
$pptApp = New-Object -ComObject PowerPoint.Application
$files = Get-ChildItem -LiteralPath $SRC -Filter *.ppt
foreach ($f in $files) {
    $dest = Join-Path $OUT ($f.BaseName + ".pptx")
    try {
        $pres = $pptApp.Presentations.Open($f.FullName, $true, $false, $false)
        $pres.SaveAs($dest, 24) # ppSaveAsOpenXMLPresentation
        $pres.Close()
        Write-Output "CONVERTED $($f.Name) -> $dest"
    } catch {
        Write-Output "FAILED $($f.Name): $($_.Exception.Message)"
    }
}
$pptApp.Quit()
[System.Runtime.InteropServices.Marshal]::ReleaseComObject($pptApp) | Out-Null
