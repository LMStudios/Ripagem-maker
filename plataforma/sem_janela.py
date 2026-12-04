"""No Windows, nenhum processo auxiliar (ffmpeg, workers, OCR) abre janela de console: o progresso fica no app."""
import os,subprocess,sys

def install():
    if os.name!='nt' or getattr(subprocess.Popen,'_ripagem_sem_janela',False):return
    flag=getattr(subprocess,'CREATE_NO_WINDOW',0x08000000)
    original=subprocess.Popen.__init__
    def init(self,*args,**kwargs):
        kwargs['creationflags']=kwargs.get('creationflags',0)|flag
        if kwargs.get('startupinfo') is None:
            info=subprocess.STARTUPINFO();info.dwFlags|=subprocess.STARTF_USESHOWWINDOW;info.wShowWindow=0;kwargs['startupinfo']=info
        original(self,*args,**kwargs)
    subprocess.Popen.__init__=init;subprocess.Popen._ripagem_sem_janela=True
    # Workers de multiprocessing usam pythonw, que não cria console.
    try:
        import multiprocessing
        windowless=os.path.join(os.path.dirname(sys.executable),'pythonw.exe')
        if os.path.exists(windowless):multiprocessing.set_executable(windowless)
    except Exception:pass

install()
