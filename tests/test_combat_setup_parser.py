import os
from pathlib import Path
import subprocess
import sys
import pytest


@pytest.mark.skipif(os.name!='nt',reason='Shipped Windows PowerShell 5 installer')
def test_installer_parses_in_shipped_windows_powershell():
    script=Path(__file__).resolve().parents[1]/'scripts'/'Prepare-CombatAI.ps1'
    command="$tokens=$null;$errors=$null;[System.Management.Automation.Language.Parser]::ParseFile('"+str(script).replace("'","''")+"',[ref]$tokens,[ref]$errors) | Out-Null; if($errors.Count){[Console]::Error.WriteLine(($errors | Out-String));exit 1}"
    result=subprocess.run(['powershell.exe','-NoProfile','-Command',command],capture_output=True,text=True)
    assert result.returncode==0,result.stderr


@pytest.mark.skipif(os.name!='nt',reason='Shipped Windows PowerShell 5 installer')
def test_installer_python_calls_are_isolated_and_stdout_remains_protocol_only():
    script=Path(__file__).resolve().parents[1]/'scripts'/'Prepare-CombatAI.ps1'
    command="$tokens=$null;$errors=$null;$ast=[System.Management.Automation.Language.Parser]::ParseFile('"+str(script).replace("'","''")+"',[ref]$tokens,[ref]$errors);$fn=$ast.Find({param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -eq 'Run-Python'},$true);Invoke-Expression $fn.Extent.Text;$python='"+sys.executable.replace("'","''")+"';Run-Python -Arguments @('-c','import sys; print(sys.flags.no_user_site)');exit $PythonExitCode"
    result=subprocess.run(['powershell.exe','-NoProfile','-Command',command],capture_output=True,text=True)
    assert result.returncode==0,result.stderr
    assert result.stdout==''
    assert result.stderr.strip()=='1'
