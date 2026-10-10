using System;
using System.IO;
using ScriptPortal.Vegas;
public class EntryPoint {
    public void FromVegas(Vegas vegas) {
        string project = Environment.GetEnvironmentVariable("BF_VALIDATE_PROJECT");
        string preview = Environment.GetEnvironmentVariable("BF_VALIDATE_PREVIEW");
        string buildScript = Environment.GetEnvironmentVariable("BF_VALIDATE_BUILD");
        if (String.IsNullOrEmpty(buildScript)) vegas.OpenFile(project);
        else vegas.RunScriptFile(buildScript);
        vegas.Project.Preview.RenderQuality = VideoRenderQuality.Draft;
        vegas.Project.Preview.FullSize = false;
        vegas.UpdateUI();
        RenderStatus result = vegas.SaveSnapshot(preview, ImageFileFormat.PNG, Timecode.FromSeconds(2));
        File.WriteAllText(preview + ".txt", result.ToString());
        vegas.Exit();
    }
}
