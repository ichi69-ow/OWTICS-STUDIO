from pathlib import Path
from studio import store as S
import sys
S.DATA=S.ROOT/'_qa/batch/data';S.OUTPUT=S.ROOT/'_qa/batch/output';S.SOURCE=S.ROOT/'_qa/batch/sources'
import app
sys.argv=['app','--no-browser','--port','8877'];app.main()
