# core/utils.py
import sys
import subprocess
from pathlib import Path

def get_app_path() -> Path:
    """Путь к директории запуска (.exe или корень проекта)"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent

def get_resource_path(relative_path: str) -> Path:
    """Путь к ресурсам (icon.ico и др.). Работает и в .py, и в .exe"""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / relative_path
    return get_app_path() / relative_path

def get_app_dir() -> Path:
    """Алиас для обратной совместимости"""
    return get_app_path()

def get_resources_dir() -> Path:
    """Путь к папке resources/ (yt-dlp.exe, ffmpeg.exe)"""
    return get_app_path() / "resources"

def show_windows_toast(title: str, message: str):
    """Системное уведомление Windows 10/11"""
    try:
        ps_script = f'''
        $xml = @"
        <toast><visual><binding template="ToastText02">
        <text id="1">{title}</text><text id="2">{message}</text>
        </binding></visual></toast>"@
        [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
        $doc = New-Object Windows.Data.Xml.Dom.XmlDocument
        $doc.LoadXml($xml)
        [Windows.UI.Notifications.ToastNotification, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
        $toast = New-Object Windows.UI.Notifications.ToastNotification $doc
        [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
        [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier("VYRO Downloader").Show($toast)
        '''
        subprocess.run(["powershell", "-Command", ps_script], capture_output=True, timeout=5)
    except Exception:
        pass