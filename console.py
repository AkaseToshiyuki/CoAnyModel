from pathlib import Path
import runpy
import sys
sys.path.insert(0,str(Path(__file__).parent/"plugins/coanymodel/scripts"))
if __name__=="__main__":
    runpy.run_module("console_local",run_name="__main__")
else:
    from console_local import create
