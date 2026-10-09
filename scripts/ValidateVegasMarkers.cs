using System;
using System.Globalization;
using System.IO;
using System.Text;
using ScriptPortal.Vegas;

public class EntryPoint
{
    public void FromVegas(Vegas vegas)
    {
        string projectPath = Environment.GetEnvironmentVariable("BF_VALIDATE_PROJECT");
        string resultPath = Environment.GetEnvironmentVariable("BF_VALIDATE_MARKERS_RESULT");
        vegas.OpenFile(projectPath);
        StringBuilder result = new StringBuilder();
        foreach (Marker marker in vegas.Project.Markers)
        {
            double seconds = marker.Position.Nanos / 10000000.0;
            result.Append(marker.Label).Append('\t').AppendLine(seconds.ToString("F6", CultureInfo.InvariantCulture));
        }
        File.WriteAllText(resultPath, result.ToString(), Encoding.UTF8);
        vegas.Exit();
    }
}
