# Crea un acceso directo en la carpeta de Inicio de Windows para que Content OS
# arranque solo (minimizado y sin abrir el navegador) al encender la computadora.
# Para desactivarlo: borra "Content OS.lnk" de la carpeta que abre Win+R -> shell:startup
$inicio = [Environment]::GetFolderPath('Startup')
$destino = Join-Path $inicio 'Content OS.lnk'
$shell = New-Object -ComObject WScript.Shell
$acceso = $shell.CreateShortcut($destino)
$acceso.TargetPath = Join-Path $PSScriptRoot 'Abrir Content OS.bat'
$acceso.Arguments = 'inicio'
$acceso.WorkingDirectory = $PSScriptRoot
$acceso.WindowStyle = 7   # minimizado
$acceso.Description = 'Content OS (Streamlit en http://localhost:8502)'
$acceso.Save()
if (Test-Path $destino) { Write-Host "Listo: Content OS arrancara al encender Windows." -ForegroundColor Green; Write-Host $destino }
else { Write-Host "No se pudo crear el acceso directo." -ForegroundColor Red }
