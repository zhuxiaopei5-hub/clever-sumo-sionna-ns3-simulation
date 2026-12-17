"""Execute paired runs in this isolated copy; identical RF inputs and seed."""
from pathlib import Path
import sys,subprocess,argparse
h=Path(__file__).resolve().parent
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--output-root',type=Path,default=h/'validated')
a=parser.parse_args()
for name,options in [('single',['--window','1']),('double',[]),('fec-check',['--diagnostic-drop-seq','7']),('repair-check',['--diagnostic-drop-seq','7','--fec','0']),('long-contact',['--frames','65536']),('short-queue',['--queue','32'])]:
    path=a.output_root/name
    subprocess.run([sys.executable,str(h/'run.py'),'--input',str(h.parent/'straight-road-reception/inputs/straight-24s'),'--output',str(path),*options],check=True)
