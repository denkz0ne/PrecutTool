// VEGAS Pro script. Usage intent:
// vegas.exe -SCRIPT BuildBlockFrontProject.cs
// Required environment:
//   BF_VEGAS_MANIFEST=C:\path\vegas_manifest.tsv
//   BF_VEGAS_OUTPUT=C:\path\BlockFront_Highlights.veg
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text;
using ScriptPortal.Vegas;

public class VegasPayload
{
    public VegasProjectSettings Project { get; set; }
    public List<VegasClip> Clips { get; set; }
}

public class VegasProjectSettings
{
    public int Width { get; set; }
    public int Height { get; set; }
    public double Fps { get; set; }
    public string Layout { get; set; }
}

public class VegasClip
{
    public string Source { get; set; }
    public double SourceIn { get; set; }
    public double SourceOut { get; set; }
    public double TimelineStart { get; set; }
    public double TimelineEnd { get; set; }
    public string Category { get; set; }
    public string Status { get; set; }
    public string Tags { get; set; }
    public string Notes { get; set; }
    public int SourceWidth { get; set; }
    public int SourceHeight { get; set; }
    public double SourceFps { get; set; }
    public double PlaybackRate { get; set; }
    public bool MuteSlowMotionAudio { get; set; }
    public int AudioChannels { get; set; }
    public string Layout { get; set; }
    public List<VegasMarker> EventMarkers { get; set; }
}

public class VegasMarker
{
    public double SourceTime { get; set; }
    public double TimelineTime { get; set; }
    public string Type { get; set; }
    public string Label { get; set; }
    public double Confidence { get; set; }
}

public class EntryPoint
{
    public void FromVegas(Vegas vegas)
    {
        string resultPath = Environment.GetEnvironmentVariable("BF_VEGAS_RESULT");
        try
        {
            BuildProject(vegas);
            if (!String.IsNullOrEmpty(resultPath)) File.WriteAllText(resultPath, "OK", Encoding.UTF8);
            string previewPath = Environment.GetEnvironmentVariable("BF_VEGAS_PREVIEW");
            if (!String.IsNullOrEmpty(previewPath)) {
                vegas.SaveSnapshot(previewPath, ImageFileFormat.PNG, Timecode.FromSeconds(2));
                vegas.Exit();
            }
        }
        catch (Exception error)
        {
            if (String.IsNullOrEmpty(resultPath)) throw;
            File.WriteAllText(resultPath, "ERROR\n" + error.ToString(), Encoding.UTF8);
        }
    }

    private void BuildProject(Vegas vegas)
    {
        string manifestPath = GetArg("manifest");
        string outputPath = GetArg("output");
        if (String.IsNullOrEmpty(manifestPath) || String.IsNullOrEmpty(outputPath))
        {
            throw new ApplicationException("Missing arguments. Set BF_VEGAS_MANIFEST and BF_VEGAS_OUTPUT.");
        }
        if (!File.Exists(manifestPath))
        {
            throw new FileNotFoundException("VEGAS manifest not found.", manifestPath);
        }

        VegasPayload payload = LoadPayload(manifestPath);
        if (payload.Clips == null || payload.Clips.Count == 0)
        {
            throw new ApplicationException("No selected clips found in VEGAS manifest.");
        }

        string logPath = Path.Combine(Path.GetDirectoryName(outputPath), "BlockFront_Highlights_vegas_bridge.log");
        using (StreamWriter log = new StreamWriter(logPath, false))
        {
            log.AutoFlush = true;
            vegas.NewProject(false, false);

            ConfigureVerticalProject(vegas, payload.Project);

            VideoTrack foregroundTrack = new VideoTrack(vegas.Project, 0, "BF Foreground Square");
            vegas.Project.Tracks.Add(foregroundTrack);
            VideoTrack backgroundTrack = new VideoTrack(vegas.Project, 1, "BF Blurred Background");
            vegas.Project.Tracks.Add(backgroundTrack);
            AudioTrack audioTrack = new AudioTrack(vegas.Project, 2, "BF Game Audio");
            vegas.Project.Tracks.Add(audioTrack);
            foreach (Track track in vegas.Project.Tracks) log.WriteLine("track[{0}]={1}", track.Index, track.Name);

            PlugInNode gaussianBlur = FindVideoFx(vegas, "Gaussian Blur", "{Svfx:com.vegascreativesoftware:gaussianblur}");
            foreach (VegasClip clip in payload.Clips)
            {
                log.WriteLine("Importing: " + clip.Source);
                if (!File.Exists(clip.Source))
                {
                    throw new FileNotFoundException("Source video missing.", clip.Source);
                }

                Media media = vegas.Project.MediaPool.Find(clip.Source);
                if (media == null)
                {
                    media = vegas.Project.MediaPool.AddMedia(clip.Source);
                }

                double duration = clip.SourceOut - clip.SourceIn;
                double timelineDuration = clip.TimelineEnd - clip.TimelineStart;
                Timecode timelineStart = Timecode.FromSeconds(clip.TimelineStart);
                Timecode length = Timecode.FromSeconds(timelineDuration > 0.0 ? timelineDuration : duration);
                Timecode sourceIn = Timecode.FromSeconds(clip.SourceIn);
                string label = String.IsNullOrEmpty(clip.Category) ? "HIGHLIGHT" : clip.Category.ToUpperInvariant();

                VideoStream videoStream = media.GetVideoStreamByIndex(0);
                if (videoStream == null)
                {
                    throw new ApplicationException("Source has no video stream: " + clip.Source);
                }

                int sourceWidth = clip.SourceWidth > 0 ? clip.SourceWidth : videoStream.Width;
                int sourceHeight = clip.SourceHeight > 0 ? clip.SourceHeight : videoStream.Height;

                VideoEvent foregroundEvent = CreateVideoEvent(foregroundTrack, media, videoStream, timelineStart, length, sourceIn, label, Path.GetFileName(clip.Source));
                foregroundEvent.PlaybackRate = clip.PlaybackRate > 0.0 ? clip.PlaybackRate : 1.0;
                foregroundEvent.MaintainAspectRatio = true;
                foregroundEvent.ResampleMode = VideoResampleMode.Disable;
                foregroundEvent.VideoMotion.ScaleToFill = true;
                ApplyCenteredCrop(foregroundEvent, sourceWidth, sourceHeight, CropMode.Square);

                VideoEvent backgroundEvent = CreateVideoEvent(backgroundTrack, media, videoStream, timelineStart, length, sourceIn, label + " BG", Path.GetFileName(clip.Source));
                backgroundEvent.PlaybackRate = clip.PlaybackRate > 0.0 ? clip.PlaybackRate : 1.0;
                backgroundEvent.MaintainAspectRatio = true;
                backgroundEvent.ResampleMode = VideoResampleMode.Disable;
                backgroundEvent.VideoMotion.ScaleToFill = true;
                ApplyCenteredCrop(backgroundEvent, sourceWidth, sourceHeight, CropMode.VerticalFill);
                ApplyGaussianBlur(backgroundEvent, gaussianBlur, log);

                AudioStream audioStream = media.GetAudioStreamByIndex(0);
                AudioEvent audioEvent = null;
                if (audioStream != null && !clip.MuteSlowMotionAudio)
                {
                    audioEvent = new AudioEvent(vegas.Project, timelineStart, length, label);
                    audioTrack.Events.Add(audioEvent);
                    Take audioTake = audioEvent.AddTake(audioStream, true, Path.GetFileName(clip.Source));
                    audioTake.Offset = sourceIn;
                }

                GroupClipEvents(vegas, foregroundEvent, backgroundEvent, audioEvent);
                vegas.Project.Regions.Add(new Region(timelineStart, length, label));
                foreach (VegasMarker marker in clip.EventMarkers)
                {
                    string markerLabel = MarkerLabel(marker);
                    vegas.Project.Markers.Add(new Marker(Timecode.FromSeconds(marker.TimelineTime), markerLabel));
                    log.WriteLine("event_marker type={0} source_time={1:0.000000} timeline_time={2:0.000000}", markerLabel, marker.SourceTime, marker.TimelineTime);
                }
                log.WriteLine("source={0}", clip.Source);
                log.WriteLine("source_in={0:0.000} source_out={1:0.000}", clip.SourceIn, clip.SourceOut);
                log.WriteLine("timeline_start={0:0.000} timeline_end={1:0.000}", clip.TimelineStart, clip.TimelineEnd);
                log.WriteLine("foreground_track=BF Foreground Square background_track=BF Blurred Background audio_track=BF Game Audio category={0}", label);
                log.WriteLine("layout=vertical_blur_square source_size={0}x{1}", sourceWidth, sourceHeight);
                log.WriteLine();
            }

            Directory.CreateDirectory(Path.GetDirectoryName(outputPath));
            bool saved = vegas.Project.SaveProject(outputPath);
            log.WriteLine("saved={0}", saved);
            log.WriteLine("output={0}", outputPath);
            if (!saved)
            {
                throw new ApplicationException("VEGAS Project.SaveProject returned false for: " + outputPath);
            }
            double projectFps = payload.Project != null && payload.Project.Fps > 0.0 ? payload.Project.Fps : 60.0;
            VerifySavedMarkers(vegas, outputPath, payload, projectFps, log);
            VerifySavedClipTiming(vegas, payload, projectFps, log);
            log.WriteLine("tracks={0} groups={1} regions={2}", vegas.Project.Tracks.Count, vegas.Project.TrackEventGroups.Count, vegas.Project.Regions.Count);
        }
    }

    private static void VerifySavedClipTiming(Vegas vegas, VegasPayload payload, double projectFps, StreamWriter log)
    {
        VideoTrack foregroundTrack = null;
        foreach (Track track in vegas.Project.Tracks)
        {
            if (track.Name == "BF Foreground Square") foregroundTrack = track as VideoTrack;
        }
        if (foregroundTrack == null)
        {
            throw new ApplicationException("Saved VEGAS project is missing the foreground video track.");
        }
        List<VideoEvent> actual = new List<VideoEvent>();
        foreach (TrackEvent trackEvent in foregroundTrack.Events)
        {
            VideoEvent videoEvent = trackEvent as VideoEvent;
            if (videoEvent != null) actual.Add(videoEvent);
        }
        if (actual.Count != payload.Clips.Count)
        {
            throw new ApplicationException(String.Format("Saved VEGAS project has {0} foreground clips; expected {1}.", actual.Count, payload.Clips.Count));
        }
        for (int i = 0; i < payload.Clips.Count; i++)
        {
            VegasClip expected = payload.Clips[i];
            VideoEvent videoEvent = actual[i];
            double expectedRate = expected.PlaybackRate > 0.0 ? expected.PlaybackRate : 1.0;
            double actualRate = videoEvent.PlaybackRate;
            double expectedLength = expected.TimelineEnd - expected.TimelineStart;
            double actualLength = videoEvent.Length.Nanos / 10000000.0;
            double tolerance = (projectFps > 0.0 ? 1.0 / projectFps : 0.02) + 0.000001;
            if (Math.Abs(actualRate - expectedRate) > 0.0001)
            {
                throw new ApplicationException(String.Format("Saved VEGAS clip {0} playback rate is {1:0.000000}; expected {2:0.000000}.", i + 1, actualRate, expectedRate));
            }
            if (Math.Abs(actualLength - expectedLength) > tolerance)
            {
                throw new ApplicationException(String.Format("Saved VEGAS clip {0} length is {1:0.000000}s; expected {2:0.000000}s at {3:0.###} FPS.", i + 1, actualLength, expectedLength, projectFps));
            }
            log.WriteLine("verified_clip index={0} project_fps={1:0.###} source_fps={2:0.###} playback_rate={3:0.000000} timeline_length={4:0.000000}", i + 1, projectFps, expected.SourceFps, actualRate, actualLength);
        }
    }

    private static string MarkerLabel(string type)
    {
        switch ((type ?? "").Trim().ToLowerInvariant())
        {
            case "kill": return "Kill";
            case "headshot": return "Headshot";
            case "no_scope": return "No-scope";
            case "death": return "Death";
            case "first_blood": return "First Blood";
            default: return String.IsNullOrEmpty(type) ? "Event" : type.Trim();
        }
    }

    private static string MarkerLabel(VegasMarker marker)
    {
        return String.IsNullOrEmpty(marker.Label) ? MarkerLabel(marker.Type) : marker.Label;
    }

    private static void VerifySavedMarkers(Vegas vegas, string outputPath, VegasPayload payload, double fps, StreamWriter log)
    {
        List<VegasMarker> expected = new List<VegasMarker>();
        foreach (VegasClip clip in payload.Clips)
        {
            if (clip.EventMarkers != null) expected.AddRange(clip.EventMarkers);
        }
        vegas.OpenFile(outputPath);
        List<Marker> actual = new List<Marker>();
        foreach (Marker marker in vegas.Project.Markers) actual.Add(marker);
        if (actual.Count != expected.Count)
        {
            throw new ApplicationException(String.Format("Saved VEGAS project has {0} event markers; expected {1}.", actual.Count, expected.Count));
        }
        double tolerance = (fps > 0.0 ? 0.5 / fps : 0.01) + 0.000001;
        foreach (VegasMarker item in expected)
        {
            string label = MarkerLabel(item);
            int matchIndex = -1;
            for (int i = 0; i < actual.Count; i++)
            {
                double actualTime = actual[i].Position.Nanos / 10000000.0;
                if (actual[i].Label == label && Math.Abs(actualTime - item.TimelineTime) <= tolerance)
                {
                    matchIndex = i;
                    log.WriteLine("verified_marker label={0} source_time={1:0.000000} timeline_time={2:0.000000}", label, item.SourceTime, actualTime);
                    break;
                }
            }
            if (matchIndex < 0)
            {
                throw new ApplicationException(String.Format("Saved VEGAS project is missing marker {0} at {1:0.000000}s.", label, item.TimelineTime));
            }
            actual.RemoveAt(matchIndex);
        }
    }

    private enum CropMode
    {
        Square,
        VerticalFill
    }

    private static void ConfigureVerticalProject(Vegas vegas, VegasProjectSettings settings)
    {
        int width = settings != null && settings.Width > 0 ? settings.Width : 1080;
        int height = settings != null && settings.Height > 0 ? settings.Height : 1920;
        double fps = settings != null && settings.Fps > 0.0 ? settings.Fps : 60.0;

        vegas.Project.Video.Width = width;
        vegas.Project.Video.Height = height;
        vegas.Project.Video.FrameRate = fps;
        vegas.Project.Video.PixelAspectRatio = 1.0;
        vegas.Project.Video.FieldOrder = VideoFieldOrder.ProgressiveScan;
        vegas.Project.Video.DeinterlaceMethod = VideoDeinterlaceMethod.None;
        vegas.Project.Video.RenderQuality = VideoRenderQuality.Best;
    }

    private static VideoEvent CreateVideoEvent(VideoTrack track, Media media, VideoStream stream, Timecode start, Timecode length, Timecode sourceIn, string label, string takeName)
    {
        VideoEvent videoEvent = new VideoEvent(track.Project, start, length, label);
        track.Events.Add(videoEvent);
        Take take = videoEvent.AddTake(stream, true, takeName);
        take.Offset = sourceIn;
        return videoEvent;
    }

    private static void ApplyCenteredCrop(VideoEvent videoEvent, int sourceWidth, int sourceHeight, CropMode mode)
    {
        float cropWidth;
        float cropHeight;

                if (mode == CropMode.Square)
                {
                    cropWidth = cropHeight = Math.Min(sourceWidth, sourceHeight);
                    videoEvent.VideoMotion.ScaleToFill = true;
                }
        else
        {
            cropHeight = sourceHeight;
            cropWidth = cropHeight * 9.0f / 16.0f;
            if (cropWidth > sourceWidth)
            {
                cropWidth = sourceWidth;
                cropHeight = cropWidth * 16.0f / 9.0f;
            }
        }

        float halfWidth = cropWidth / 2.0f;
        float halfHeight = cropHeight / 2.0f;
        float centerX = sourceWidth / 2.0f;
        float centerY = sourceHeight / 2.0f;
        VideoMotionKeyframe keyframe = videoEvent.VideoMotion.Keyframes[0];
        keyframe.Bounds = new VideoMotionBounds(
            centerX - halfWidth, centerY - halfHeight,
            centerX + halfWidth, centerY - halfHeight,
            centerX + halfWidth, centerY + halfHeight,
            centerX - halfWidth, centerY + halfHeight
        );
        keyframe.Center = new VideoMotionVertex(centerX, centerY);
    }

    private static PlugInNode FindVideoFx(Vegas vegas, string fullName, string uniqueId)
    {
        PlugInNode byName = vegas.VideoFX.GetChildByName(fullName);
        if (byName != null)
        {
            return byName;
        }
        return vegas.VideoFX.FindChildByUniqueID(uniqueId);
    }

    private static void ApplyGaussianBlur(VideoEvent videoEvent, PlugInNode gaussianBlur, StreamWriter log)
    {
        if (gaussianBlur == null)
        {
            throw new ApplicationException("VEGAS Gaussian Blur plugin was not found.");
        }

        Effect blur = videoEvent.Effects.AddEffect(gaussianBlur);
        blur.ApplyBeforePanCrop = false;
        if (blur.IsOFX)
        {
            OFXDoubleParameter horizontal = blur.OFXEffect.FindParameterByName("HorizontalRange") as OFXDoubleParameter;
            OFXDoubleParameter vertical = blur.OFXEffect.FindParameterByName("VerticalRange") as OFXDoubleParameter;
            if (horizontal == null || vertical == null)
                throw new ApplicationException("Gaussian Blur range parameters were not found.");
            if (horizontal != null)
            {
                horizontal.Value = 0.11;
                horizontal.ParameterChanged();
            }
            if (vertical != null)
            {
                vertical.Value = 0.11;
                vertical.ParameterChanged();
            }
            blur.OFXEffect.AllParametersChanged();
        }
    }

    private static void GroupClipEvents(Vegas vegas, VideoEvent foregroundEvent, VideoEvent backgroundEvent, AudioEvent audioEvent)
    {
        TrackEventGroup group = new TrackEventGroup(vegas.Project);
        vegas.Project.TrackEventGroups.Add(group);
        group.Add(foregroundEvent);
        group.Add(backgroundEvent);
        if (audioEvent != null)
        {
            group.Add(audioEvent);
        }
    }

    private static VegasPayload LoadPayload(string manifestPath)
    {
        VegasPayload payload = new VegasPayload();
        payload.Project = new VegasProjectSettings { Width = 1080, Height = 1920, Fps = 60.0, Layout = "vertical_blur_square" };
        payload.Clips = new List<VegasClip>();
        foreach (string line in File.ReadAllLines(manifestPath, Encoding.UTF8))
        {
            if (String.IsNullOrWhiteSpace(line))
            {
                continue;
            }
            string[] parts = line.Split('\t');
            if (parts.Length == 0)
            {
                continue;
            }
            if (parts[0] == "PROJECT" && parts.Length >= 5)
            {
                payload.Project = new VegasProjectSettings
                {
                    Width = ParseInt(parts[1], 1080),
                    Height = ParseInt(parts[2], 1920),
                    Fps = ParseDouble(parts[3], 60.0),
                    Layout = Decode(parts[4])
                };
            }
            else if (parts[0] == "CLIP" && parts.Length >= 17)
            {
                payload.Clips.Add(new VegasClip
                {
                    Source = Decode(parts[1]),
                    SourceIn = ParseDouble(parts[2], 0.0),
                    SourceOut = ParseDouble(parts[3], 0.0),
                    TimelineStart = ParseDouble(parts[4], 0.0),
                    TimelineEnd = ParseDouble(parts[5], 0.0),
                    Category = Decode(parts[6]),
                    Status = Decode(parts[7]),
                    Tags = Decode(parts[8]),
                    Notes = Decode(parts[9]),
                    SourceWidth = ParseInt(parts[10], 0),
                    SourceHeight = ParseInt(parts[11], 0),
                    SourceFps = ParseDouble(parts[12], 0.0),
                    AudioChannels = ParseInt(parts[13], 0),
                    Layout = Decode(parts[14]),
                    PlaybackRate = ParseDouble(parts[15], 1.0),
                    MuteSlowMotionAudio = parts[16] == "1",
                    EventMarkers = new List<VegasMarker>()
                });
            }
            else if (parts[0] == "MARKER" && parts.Length >= 6)
            {
                int clipIndex = ParseInt(parts[1], -1);
                if (clipIndex >= 0 && clipIndex < payload.Clips.Count)
                {
                    payload.Clips[clipIndex].EventMarkers.Add(new VegasMarker
                    {
                        TimelineTime = ParseDouble(parts[2], 0.0),
                        SourceTime = ParseDouble(parts[3], 0.0),
                        Type = Decode(parts[4]),
                        Confidence = ParseDouble(parts[5], 0.0),
                        Label = parts.Length > 6 ? Decode(parts[6]) : null
                    });
                }
            }
        }
        return payload;
    }

    private static string Decode(string value)
    {
        if (String.IsNullOrEmpty(value))
        {
            return "";
        }
        return Encoding.UTF8.GetString(Convert.FromBase64String(value));
    }

    private static int ParseInt(string value, int fallback)
    {
        int parsed;
        return Int32.TryParse(value, NumberStyles.Integer, CultureInfo.InvariantCulture, out parsed) ? parsed : fallback;
    }

    private static double ParseDouble(string value, double fallback)
    {
        double parsed;
        return Double.TryParse(value, NumberStyles.Float, CultureInfo.InvariantCulture, out parsed) ? parsed : fallback;
    }

    private static string GetArg(string name)
    {
        string prefix = "--" + name + "=";
        foreach (string arg in Environment.GetCommandLineArgs())
        {
            if (arg.StartsWith(prefix, StringComparison.OrdinalIgnoreCase))
            {
                return arg.Substring(prefix.Length).Trim('"');
            }
        }
        string envName = "BF_VEGAS_" + name.ToUpperInvariant();
        string envValue = Environment.GetEnvironmentVariable(envName);
        if (!String.IsNullOrEmpty(envValue))
        {
            return envValue.Trim('"');
        }
        return null;
    }
}
