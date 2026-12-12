package main

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"math"
	"os"
	"path/filepath"
	"strings"
	"syscall"
	"time"

	"github.com/lxn/walk"
	. "github.com/lxn/walk/declarative"
	"golang.org/x/sys/windows"
)

type options struct {
	preset, outputLang, speechLang                                            string
	transcribe, detailedSpeech, audio, visual, facecam, voiceIsolation, judge bool
	audioTrack                                                                int
	facecamROI                                                                *FacecamROI
	min, max, limit                                                           int
}

type persistedUserOptions struct {
	Preset         string      `json:"preset"`
	OutputLang     string      `json:"output_lang"`
	SpeechLang     string      `json:"speech_lang"`
	Transcribe     *bool       `json:"transcribe,omitempty"`
	DetailedSpeech *bool       `json:"detailed_speech,omitempty"`
	Audio          *bool       `json:"audio,omitempty"`
	Visual         *bool       `json:"visual,omitempty"`
	Facecam        *bool       `json:"facecam,omitempty"`
	VoiceIsolation *bool       `json:"voice_isolation,omitempty"`
	Judge          *bool       `json:"judge,omitempty"`
	AudioTrack     *int        `json:"audio_track,omitempty"`
	FacecamROI     *FacecamROI `json:"facecam_roi,omitempty"`
	Min            int         `json:"min"`
	Max            int         `json:"max"`
	Limit          int         `json:"limit"`
	ExportFormats  []string    `json:"export_formats,omitempty"`
	LongMinutes    int         `json:"long_minutes,omitempty"`
	ExportVertical *bool       `json:"export_vertical,omitempty"`
}

func (u *desk) loadUserOptions() {
	if u.optsPrefs == "" {
		return
	}
	b, err := os.ReadFile(u.optsPrefs)
	if err != nil {
		return
	}
	var saved persistedUserOptions
	if err := json.Unmarshal(b, &saved); err != nil {
		return
	}
	for _, p := range editPresets {
		if saved.Preset == p.id {
			u.opts.preset = saved.Preset
			break
		}
	}
	if saved.OutputLang == "en" || saved.OutputLang == "pt" {
		u.opts.outputLang = saved.OutputLang
	}
	for _, id := range []string{"auto", "pt", "en", "ja", "es"} {
		if saved.SpeechLang == id {
			u.opts.speechLang = saved.SpeechLang
			break
		}
	}
	if saved.Transcribe != nil {
		u.opts.transcribe = *saved.Transcribe
	}
	if saved.DetailedSpeech != nil {
		u.opts.detailedSpeech = *saved.DetailedSpeech
	}
	if saved.Audio != nil {
		u.opts.audio = *saved.Audio
	}
	if saved.Visual != nil {
		u.opts.visual = *saved.Visual
	}
	if saved.Facecam != nil {
		u.opts.facecam = *saved.Facecam
	}
	if saved.VoiceIsolation != nil {
		u.opts.voiceIsolation = *saved.VoiceIsolation
	}
	if saved.Judge != nil {
		u.opts.judge = *saved.Judge
	}
	if saved.AudioTrack != nil && *saved.AudioTrack >= -1 {
		u.opts.audioTrack = *saved.AudioTrack
	}
	if saved.FacecamROI != nil && saved.FacecamROI.W >= 0.02 && saved.FacecamROI.H >= 0.02 {
		cp := *saved.FacecamROI
		u.opts.facecamROI = &cp
	}
	if saved.Min >= 1 && saved.Min <= 900 {
		u.opts.min = saved.Min
	}
	if saved.Max >= u.opts.min && saved.Max <= 900 {
		u.opts.max = saved.Max
	}
	if saved.Limit >= 1 && saved.Limit <= 250 {
		u.opts.limit = saved.Limit
	}
	if len(saved.ExportFormats) > 0 {
		allowed := map[string]bool{"xml": true, "posts": true, "mp4": true, "csv": true, "json": true}
		valid := make([]string, 0, len(saved.ExportFormats))
		for _, f := range saved.ExportFormats {
			if allowed[f] {
				valid = append(valid, f)
			}
		}
		if len(valid) > 0 {
			u.exportFormats = valid
		}
	}
	if saved.LongMinutes > 0 {
		u.longMinutes = saved.LongMinutes
	}
	if saved.ExportVertical != nil {
		u.exportVertical = *saved.ExportVertical
	}
}

func (u *desk) saveUserOptions() {
	if u.optsPrefs == "" {
		return
	}
	o := u.opts
	audioTrack := o.audioTrack
	vertical := u.exportVertical
	transcribe, detailedSpeech, audio, visual, facecam, voiceIso, judge := o.transcribe, o.detailedSpeech, o.audio, o.visual, o.facecam, o.voiceIsolation, o.judge
	var roiCopy *FacecamROI
	if o.facecamROI != nil {
		cp := *o.facecamROI
		roiCopy = &cp
	}
	saved := persistedUserOptions{
		Preset:         o.preset,
		OutputLang:     o.outputLang,
		SpeechLang:     o.speechLang,
		Transcribe:     &transcribe,
		DetailedSpeech: &detailedSpeech,
		Audio:          &audio,
		Visual:         &visual,
		Facecam:        &facecam,
		VoiceIsolation: &voiceIso,
		Judge:          &judge,
		AudioTrack:     &audioTrack,
		FacecamROI:     roiCopy,
		Min:            o.min,
		Max:            o.max,
		Limit:          o.limit,
		ExportFormats:  append([]string(nil), u.exportFormats...),
		ExportVertical: &vertical,
		LongMinutes:    u.longMinutes,
	}
	b, err := json.MarshalIndent(saved, "", "  ")
	if err != nil {
		return
	}
	dir := filepath.Dir(u.optsPrefs)
	if err := os.MkdirAll(dir, 0755); err != nil {
		return
	}
	f, err := os.CreateTemp(dir, ".user-options-*")
	if err != nil {
		return
	}
	defer os.Remove(f.Name())
	if _, err := f.Write(b); err != nil {
		_ = f.Close()
		return
	}
	if err := f.Close(); err != nil {
		return
	}
	_ = os.Rename(f.Name(), u.optsPrefs)
}

type presetDef struct {
	id, pt, en      string
	min, max, limit int
}

var editPresets = []presetDef{
	{id: "funny_moments", pt: "Funny Moments (cortes rápidos · 5–55s)", en: "Funny Moments (fast cuts · 5–55s)", min: 5, max: 55, limit: 60},
	{id: "best_moments", pt: "Best Moments / História (cenas longas · 10–240s)", en: "Best Moments / Story Edit (long arcs · 10–240s)", min: 10, max: 240, limit: 45},
	{id: "short_clips", pt: "Clipes Curtos / Reels (independentes · 15–90s)", en: "Short Clips / Reels (standalone · 15–90s)", min: 15, max: 90, limit: 20},
}

func presetIndex(id string) int {
	for i, p := range editPresets {
		if p.id == id {
			return i
		}
	}
	return 0
}

func formatTrackLabel(tr AudioTrack, pt bool) string {
	ch := fmt.Sprintf("%dch", tr.Channels)
	if tr.Channels == 1 {
		if pt {
			ch = "mono"
		} else {
			ch = "mono"
		}
	} else if tr.Channels == 2 {
		if pt {
			ch = "estéreo"
		} else {
			ch = "stereo"
		}
	}
	parts := []string{fmt.Sprintf("Faixa %d", tr.AudioIndex+1)}
	if !pt {
		parts[0] = fmt.Sprintf("Track %d", tr.AudioIndex+1)
	}
	if strings.TrimSpace(tr.Title) != "" {
		parts = append(parts, strings.TrimSpace(tr.Title))
	}
	if tr.Codec != "" {
		parts = append(parts, fmt.Sprintf("%s · %s", ch, tr.Codec))
	} else {
		parts = append(parts, ch)
	}
	return strings.Join(parts, " · ")
}

func (u *desk) analysisDialog(path string) {
	t := u.t
	var d *walk.Dialog
	var basic, advanced *walk.Composite
	var toggle *walk.PushButton
	var accept, cancel, probeBtn, facecamBtn, aiBtn *walk.PushButton
	var chat, video *walk.LineEdit
	var audio, transcribe, visual, voiceIso, facecamBox, judge, detailed *walk.CheckBox
	var presetBox, langBox, trackBox, speechBox *walk.ComboBox
	var facecamLabel, aiLabel *walk.Label
	var lo, hi, count *walk.NumberEdit

	presetLabels := make([]string, len(editPresets))
	for i, p := range editPresets {
		presetLabels[i] = t(p.pt, p.en)
	}
	curPresetIdx := presetIndex(u.opts.preset)
	langIDs := []string{"en", "pt"}
	langLabels := []string{"English", "Português (BR)"}
	curLangIdx := 0
	if u.opts.outputLang == "pt" {
		curLangIdx = 1
	}

	speechIDs := []string{"auto", "pt", "en", "ja", "es"}
	speechIndex := 0
	for i, id := range speechIDs {
		if id == u.opts.speechLang {
			speechIndex = i
		}
	}
	var probed ProbeResult
	var hasProbe bool
	var trackIDs = []int{-1}
	var currentROI *FacecamROI
	if u.opts.facecamROI != nil {
		cp := *u.opts.facecamROI
		currentROI = &cp
	}

	num := func(ptr **walk.NumberEdit, value, limit int) NumberEdit {
		return NumberEdit{AssignTo: ptr, MinValue: 1, MaxValue: float64(limit), Value: float64(value), Decimals: 0}
	}
	updateFacecamText := func() {
		if facecamLabel != nil {
			facecamLabel.SetText(formatROI(currentROI, probed.Meta.Width, probed.Meta.Height, u.Lang != "en"))
		}
	}
	updateAIText := func() {
		if aiLabel != nil {
			aiLabel.SetText(u.aiSummary())
		}
	}
	applyTracks := func(tracks []AudioTrack) {
		labels := []string{t("Padrão / Mix principal (Faixa 1)", "Default / Primary mix (Track 1)")}
		trackIDs = []int{-1}
		selIdx := 0
		for _, tr := range tracks {
			labels = append(labels, formatTrackLabel(tr, u.Lang != "en"))
			trackIDs = append(trackIDs, tr.AudioIndex)
			if tr.AudioIndex == u.opts.audioTrack {
				selIdx = len(trackIDs) - 1
			}
		}
		if trackBox != nil {
			_ = trackBox.SetModel(labels)
			_ = trackBox.SetCurrentIndex(selIdx)
		}
	}
	probeCtx, probeCancel := context.WithCancel(context.Background())
	closed := false
	probeSeq := 0
	var activeProbeCancel context.CancelFunc
	defer func() {
		closed = true
		if activeProbeCancel != nil {
			activeProbeCancel()
		}
		probeCancel()
	}()
	runProbe := func(videoPath string, openFacecam bool) {
		clean := strings.Trim(strings.TrimSpace(videoPath), "\"")
		info, err := os.Stat(clean)
		if err != nil || !info.Mode().IsRegular() {
			if openFacecam {
				walk.MsgBox(d, title, t("Escolha primeiro um arquivo de vídeo válido.", "Choose a valid video file first."), walk.MsgBoxIconWarning)
			}
			return
		}
		probeSeq++
		seq := probeSeq
		if activeProbeCancel != nil {
			activeProbeCancel()
		}
		pctx, pcancel := context.WithCancel(probeCtx)
		activeProbeCancel = pcancel
		if probeBtn != nil {
			probeBtn.SetEnabled(false)
		}
		if facecamBtn != nil {
			facecamBtn.SetEnabled(false)
		}
		go func() {
			defer pcancel()
			res, perr := probeVideoSync(pctx, clean, nil, true)
			if pctx.Err() != nil {
				return
			}
			d.Synchronize(func() {
				if closed || seq != probeSeq {
					return
				}
				if probeBtn != nil {
					probeBtn.SetEnabled(true)
				}
				if facecamBtn != nil {
					facecamBtn.SetEnabled(true)
				}
				if perr != nil {
					if openFacecam && !errors.Is(perr, context.Canceled) {
						walk.MsgBox(d, title, perr.Error(), walk.MsgBoxIconWarning)
					}
					return
				}
				probed = res
				hasProbe = true
				applyTracks(res.Meta.AudioTracks)
				updateFacecamText()
				if openFacecam {
					if updated, ok := u.facecamDialog(d, clean, probed, currentROI); ok {
						currentROI = updated
						if currentROI != nil && facecamBox != nil {
							facecamBox.SetChecked(true)
						}
						updateFacecamText()
					}
				}
			})
		}()
	}

	err := u.dialog(Dialog{
		AssignTo:      &d,
		Title:         t("Analisar gravação", "Analyze recording"),
		DefaultButton: &accept,
		CancelButton:  &cancel,
		MinSize:       Size{Width: 560},
		Layout:        VBox{Margins: Margins{Left: 18, Top: 14, Right: 18, Bottom: 14}, Spacing: 7},
		Children: []Widget{
			Label{Text: t("Vídeo da live", "Stream recording"), Font: font(14, true)},
			Composite{Layout: HBox{MarginsZero: true}, Children: []Widget{
				LineEdit{AssignTo: &video, Text: path},
				PushButton{Text: t("Procurar vídeo…", "Browse video…"), OnClicked: func() {
					f := walk.FileDialog{Title: t("Escolha a gravação", "Choose a recording"), Filter: "MP4, MKV, MOV|*.mp4;*.mkv;*.mov", FilePath: video.Text()}
					if ok, err := f.ShowOpen(d); err != nil {
						walk.MsgBox(d, title, err.Error(), walk.MsgBoxIconWarning)
					} else if ok {
						video.SetText(f.FilePath)
						hasProbe = false
						runProbe(f.FilePath, false)
					}
				}},
			}},
			Composite{AssignTo: &basic, Layout: VBox{MarginsZero: true, Spacing: 8}, Children: []Widget{

				Composite{Layout: Grid{Columns: 2, MarginsZero: true}, Children: []Widget{
					Label{Text: t("Tipo de corte", "Clip style")},
					ComboBox{
						AssignTo:     &presetBox,
						Model:        presetLabels,
						CurrentIndex: curPresetIdx,
						OnCurrentIndexChanged: func() {
							idx := presetBox.CurrentIndex()
							if idx < 0 || idx >= len(editPresets) {
								return
							}
							p := editPresets[idx]
							if lo != nil {
								_ = lo.SetValue(float64(p.min))
							}
							if hi != nil {
								_ = hi.SetValue(float64(p.max))
							}
							if count != nil {
								_ = count.SetValue(float64(p.limit))
							}
						},
					},
					Label{Text: t("Idioma dos títulos", "Title language")},
					ComboBox{
						AssignTo:     &langBox,
						Model:        langLabels,
						CurrentIndex: curLangIdx,
					},
				}},
				Label{Text: t("Detectar momentos por", "Detect moments using"), Font: font(10, true)},
				Composite{Layout: HBox{MarginsZero: true, Spacing: 14}, Children: []Widget{
					CheckBox{AssignTo: &audio, Checked: u.opts.audio, Text: t("Áudio", "Audio"), ToolTipText: t("Volume, risadas e reações", "Volume, laughter and reactions")},
					CheckBox{AssignTo: &transcribe, Checked: u.opts.transcribe, Text: t("Transcrição", "Transcript"), ToolTipText: t("Usar as falas da gravação", "Use recorded speech")},
					CheckBox{AssignTo: &visual, Checked: u.opts.visual, Text: t("Movimento", "Motion"), ToolTipText: t("Buscar mudanças de cena", "Look for scene changes")}, HSpacer{},
				}},
				Composite{Layout: Grid{Columns: 2, MarginsZero: true}, Children: []Widget{
					Label{Text: t("Duração mínima do corte (s)", "Minimum clip length (s)")}, num(&lo, u.opts.min, 900),
					Label{Text: t("Duração máxima do corte (s)", "Maximum clip length (s)")}, num(&hi, u.opts.max, 900),
					Label{Text: t("Quantidade máxima de destaques", "Maximum highlights")}, num(&count, u.opts.limit, 250),
				}},
			}},
			Composite{AssignTo: &advanced, Visible: false, Layout: VBox{MarginsZero: true, Spacing: 6}, Children: []Widget{
				Composite{Layout: HBox{MarginsZero: true}, Children: []Widget{
					Label{Text: t("Idioma da fala", "Spoken language")},
					ComboBox{AssignTo: &speechBox, Model: []string{t("Automático", "Automatic"), "Português", "English", "日本語", "Español"}, CurrentIndex: speechIndex},
					CheckBox{AssignTo: &detailed, Checked: u.opts.detailedSpeech, Text: t("Transcrição detalhada (mais lenta)", "Detailed transcription (slower)")},
				}},
				Label{Text: t("Áudio da gravação", "Recording audio"), Font: font(10, true)},
				Composite{Layout: HBox{MarginsZero: true}, Children: []Widget{
					Label{Text: t("Faixa de áudio do microfone (OBS):", "OBS microphone audio track:")},
					ComboBox{
						AssignTo:     &trackBox,
						Model:        []string{t("Padrão / Mix principal (Faixa 1)", "Default / Primary mix (Track 1)")},
						CurrentIndex: 0,
					},
					PushButton{AssignTo: &probeBtn, Text: t("Ler faixas", "Read tracks"), OnClicked: func() {
						runProbe(video.Text(), false)
					}},
				}},
				CheckBox{
					AssignTo: &voiceIso,
					Checked:  u.opts.voiceIsolation,
					Text:     t("Destacar a voz sobre o som do jogo", "Emphasize speech over game audio"),
				},
				Composite{Layout: HBox{MarginsZero: true}, Children: []Widget{
					CheckBox{AssignTo: &facecamBox, Checked: u.opts.facecam, Text: t("Facecam / Avatar VTuber · expressões e movimento", "Facecam / VTuber Avatar · expression and movement")},
					HSpacer{},
					PushButton{AssignTo: &facecamBtn, Text: t("Marcar Facecam no vídeo…", "Select Facecam/Avatar region…"), OnClicked: func() {
						clean := strings.Trim(strings.TrimSpace(video.Text()), "\"")
						if hasProbe && probed.Meta.Path != "" && strings.EqualFold(filepath.Clean(probed.Meta.Path), filepath.Clean(clean)) && probed.Frame != "" {
							if updated, ok := u.facecamDialog(d, clean, probed, currentROI); ok {
								currentROI = updated
								if currentROI != nil {
									facecamBox.SetChecked(true)
								}
								updateFacecamText()
							}
							return
						}
						runProbe(clean, true)
					}},
				}},
				Label{AssignTo: &facecamLabel, Text: formatROI(currentROI, 0, 0, u.Lang != "en"), NoPrefix: true},
				Composite{Layout: HBox{MarginsZero: true}, Children: []Widget{
					CheckBox{AssignTo: &judge, Checked: u.opts.judge, Text: t("IA · refinar categorias, contexto, descrição e hashtags", "AI · refine categories, context, description and hashtags")},
					HSpacer{},
					PushButton{AssignTo: &aiBtn, Text: t("Configurar IA…", "Configure AI…"), OnClicked: func() {
						if u.aiConfigDialog(d) {
							updateAIText()
						}
					}},
				}},
				Label{AssignTo: &aiLabel, Text: u.aiSummary(), NoPrefix: true},
				Label{Text: t("Chat da live (opcional)", "Stream chat (optional)")},
				Composite{Layout: HBox{MarginsZero: true}, Children: []Widget{
					LineEdit{AssignTo: &chat, Text: u.chat},
					PushButton{Text: t("Procurar…", "Browse…"), OnClicked: func() {
						dlg := walk.FileDialog{Title: t("Escolha o chat", "Choose chat file"), Filter: "Chat (*.json, *.csv)|*.json;*.csv"}
						if ok, e := dlg.ShowOpen(d); e != nil {
							u.error(e)
						} else if ok {
							chat.SetText(dlg.FilePath)
						}
					}},
				}},
			}},
			Composite{Layout: HBox{MarginsZero: true}, Children: []Widget{
				PushButton{AssignTo: &toggle, Text: t("Opções avançadas…", "Advanced options…"), OnClicked: func() {
					show := !advanced.Visible()
					advanced.SetVisible(show)
					basic.SetVisible(!show)
					if show {
						toggle.SetText(t("Voltar aos ajustes de corte", "Back to clip settings"))
					} else {
						toggle.SetText(t("Opções avançadas…", "Advanced options…"))
					}
					d.SetSize(d.MinSize())
				}},
				HSpacer{},
				PushButton{AssignTo: &cancel, Text: t("Cancelar", "Cancel"), OnClicked: func() { d.Cancel() }},
				PushButton{AssignTo: &accept, Text: t("Analisar vídeo", "Analyze video"), OnClicked: func() {
					path = strings.Trim(strings.TrimSpace(video.Text()), "\"")
					if info, err := os.Stat(path); err != nil || !info.Mode().IsRegular() {
						walk.MsgBox(d, title, t("Escolha um arquivo MP4, MKV ou MOV no computador.", "Choose an MP4, MKV or MOV on your computer."), walk.MsgBoxIconWarning)
						return
					}
					if lo.Value() > hi.Value() {
						walk.MsgBox(d, title, t("O mínimo precisa ser menor ou igual ao máximo.", "Minimum length must be at most the maximum."), walk.MsgBoxIconWarning)
						return
					}
					if facecamBox.Checked() && currentROI == nil {
						walk.MsgBox(d, title, t("Marque a região da Facecam no vídeo ou desmarque a opção Facecam.", "Mark the Facecam region on the video or uncheck Facecam."), walk.MsgBoxIconWarning)
						return
					}
					if !audio.Checked() && !transcribe.Checked() && !visual.Checked() && !facecamBox.Checked() && strings.TrimSpace(chat.Text()) == "" {
						walk.MsgBox(d, title, t("Selecione um sinal ou adicione o chat.", "Select a signal or add a chat file."), walk.MsgBoxIconWarning)
						return
					}
					selectedTrack := u.opts.audioTrack
					if hasProbe {
						selectedTrack = -1
						if idx := trackBox.CurrentIndex(); idx >= 0 && idx < len(trackIDs) {
							selectedTrack = trackIDs[idx]
						}
					}
					selectedPreset := editPresets[0].id
					if idx := presetBox.CurrentIndex(); idx >= 0 && idx < len(editPresets) {
						selectedPreset = editPresets[idx].id
					}
					selectedLang := "en"
					if idx := langBox.CurrentIndex(); idx >= 0 && idx < len(langIDs) {
						selectedLang = langIDs[idx]
					}
					selectedSpeech := "auto"
					if idx := speechBox.CurrentIndex(); idx >= 0 && idx < len(speechIDs) {
						selectedSpeech = speechIDs[idx]
					}
					var savedROI *FacecamROI
					if currentROI != nil {
						cp := *currentROI
						savedROI = &cp
					}
					u.opts = options{
						speechLang:     selectedSpeech,
						detailedSpeech: detailed.Checked(),
						preset:         selectedPreset,
						outputLang:     selectedLang,
						transcribe:     transcribe.Checked(),
						audio:          audio.Checked(),
						visual:         visual.Checked(),
						facecam:        facecamBox.Checked(),
						voiceIsolation: voiceIso.Checked(),
						judge:          judge.Checked(),
						audioTrack:     selectedTrack,
						facecamROI:     savedROI,
						min:            int(lo.Value()),
						max:            int(hi.Value()),
						limit:          int(count.Value()),
					}
					u.source, u.chat = path, strings.TrimSpace(chat.Text())
					u.saveUserOptions()
					d.Accept()
				}},
			}},
		},
	}).Create(u.mw)
	if err != nil {
		u.error(err)
		return
	}
	d.Closing().Attach(func(*bool, walk.CloseReason) {
		closed = true
		if activeProbeCancel != nil {
			activeProbeCancel()
		}
		probeCancel()
	})
	d.Starting().Attach(func() {
		if strings.TrimSpace(path) != "" {
			runProbe(path, false)
		}
	})
	if d.Run() != walk.DlgCmdOK {
		return
	}
	o := u.opts
	reqOpts := map[string]any{
		"path":               u.source,
		"chat":               u.chat,
		"preset":             o.preset,
		"output_language":    o.outputLang,
		"transcription":      o.transcribe,
		"speech_language":    o.speechLang,
		"fast_transcription": !o.detailedSpeech,
		"audio":              o.audio,
		"visual":             o.visual,
		"facecam":            o.facecam,
		"voice_isolation":    o.voiceIsolation,
		"audio_track":        o.audioTrack,
		"judge":              o.judge,
		"min_seconds":        o.min,
		"max_seconds":        o.max,
		"top_n":              o.limit,
		"ai": map[string]any{
			"provider": u.ai.Provider,
			"endpoint": u.ai.Endpoint,
			"model":    u.ai.Model,
			"api_key":  u.ai.APIKey,
			"vision":   u.ai.Vision,
		},
	}
	if o.facecam && o.facecamROI != nil {
		reqOpts["facecam_roi"] = map[string]any{
			"x": o.facecamROI.X,
			"y": o.facecamROI.Y,
			"w": o.facecamROI.W,
			"h": o.facecamROI.H,
		}
	}
	u.operate(map[string]any{"action": "analyze", "options": reqOpts})
}

func (u *desk) exportDialog() {
	var d *walk.Dialog
	var ok, cancel *walk.PushButton
	var vertical *walk.CheckBox
	var checks [5]*walk.CheckBox
	formats := []string{"xml", "posts", "mp4", "csv", "json"}
	labels := []string{
		"Adobe Premiere Pro  ·  XML",
		u.t("Posts prontos (descrição + contexto + hashtags)  ·  posts.txt", "Ready-to-share posts (description + context + hashtags)  ·  posts.txt"),
		u.t("Vídeos individuais  ·  MP4", "Individual videos  ·  MP4"),
		u.t("Planilha de cortes (com categorias e posts)  ·  CSV", "Clip spreadsheet (with categories & posts)  ·  CSV"),
		u.t("Dados dos cortes (com categorias e posts)  ·  JSON", "Clip data (with categories & posts)  ·  JSON"),
	}
	defaultChecked := map[string]bool{}
	for _, f := range u.exportFormats {
		defaultChecked[f] = true
	}
	if len(defaultChecked) == 0 {
		defaultChecked["xml"] = true
	}
	hasApproved := false
	for _, clip := range u.project.Clips {
		if clip.Status == "approved" {
			hasApproved = true
			break
		}
	}
	modes := []string{u.t("Compilação de destaques", "Highlight compilation")}
	if hasApproved {
		modes = []string{u.t("Shorts aprovados", "Approved Shorts"), u.t("Shorts e compilação", "Shorts and compilation"), modes[0]}
	}
	var mode *walk.ComboBox
	var shortBox, longBox *walk.Composite
	var minutes *walk.NumberEdit
	useShorts := func() bool { return hasApproved && mode.CurrentIndex() != 2 }
	useLong := func() bool { return !hasApproved || mode.CurrentIndex() != 0 }
	maxMinutes := max(1, int(math.Ceil(u.project.Meta.Duration/60)))
	initialMinutes := min(max(1, u.longMinutes), maxMinutes)
	shortFields := []Widget{}
	for i, label := range labels {
		shortFields = append(shortFields, CheckBox{AssignTo: &checks[i], Text: label, Checked: defaultChecked[formats[i]]})
	}
	shortFields = append(shortFields, CheckBox{AssignTo: &vertical, Checked: u.exportVertical, Text: u.t("Formato vertical para Shorts (1080 × 1920)", "Vertical Shorts (1080 × 1920)")},
		PushButton{Text: u.t("Editar texto do corte selecionado…", "Edit selected clip’s post…"), Enabled: u.clip() != nil, OnClicked: func() {
			d.Cancel()
			u.listOpen = false
			u.arrangeReview()
			u.showEditor(true)
		}})
	var selected []string
	var requested int
	portrait := u.exportVertical
	children := []Widget{
		Label{Text: u.t("O que você quer exportar?", "What do you want to export?"), Font: font(14, true)},
		ComboBox{AssignTo: &mode, Model: modes, CurrentIndex: 0, OnCurrentIndexChanged: func() {
			if shortBox != nil && longBox != nil {
				shortBox.SetVisible(useShorts())
				longBox.SetVisible(useLong())
				d.SetSize(d.MinSize())
			}
		}},
		Label{Visible: !hasApproved, Text: u.t("Aprove um corte para também exportar Shorts.", "Approve a clip to also export Shorts.")},
		Composite{AssignTo: &shortBox, Visible: hasApproved, Layout: VBox{MarginsZero: true}, Children: shortFields},
		Composite{AssignTo: &longBox, Visible: !hasApproved, Layout: VBox{MarginsZero: true}, Children: []Widget{
			Composite{Layout: HBox{MarginsZero: true}, Children: []Widget{
				Label{Text: u.t("Duração desejada (minutos)", "Target length (minutes)")},
				NumberEdit{AssignTo: &minutes, Decimals: 0, MinValue: 1, MaxValue: float64(maxMinutes), Value: float64(initialMinutes), Increment: 1}}},
			TextLabel{Text: u.t("Reúne os melhores momentos em ordem, com capítulos no MP4 e marcações para o Premiere. A duração pode ser menor se faltar material.", "Combines the strongest moments in order, with MP4 chapters and Premiere markers. The result can be shorter if there is insufficient footage.")},
		}},
		Composite{Layout: HBox{MarginsZero: true}, Children: []Widget{HSpacer{}, PushButton{AssignTo: &cancel, Text: u.t("Cancelar", "Cancel"), OnClicked: func() { d.Cancel() }},
			PushButton{AssignTo: &ok, Text: u.t("Exportar", "Export"), OnClicked: func() {
				selected = nil
				if useShorts() {
					for i, c := range checks {
						if c.Checked() {
							selected = append(selected, formats[i])
						}
					}
					if len(selected) == 0 {
						walk.MsgBox(d, title, u.t("Escolha um formato para os Shorts.", "Choose a format for the Shorts."), walk.MsgBoxIconWarning)
						return
					}
					portrait = vertical.Checked()
				}
				if useLong() {
					requested = int(minutes.Value())
					if requested < 1 || requested > maxMinutes {
						walk.MsgBox(d, title, fmt.Sprintf(u.t("Escolha de 1 a %d minutos.", "Choose between 1 and %d minutes."), maxMinutes), walk.MsgBoxIconWarning)
						return
					}
				}
				d.Accept()
			}},
		}},
	}
	choice, err := u.dialog(Dialog{AssignTo: &d, Title: u.t("Exportação", "Export"), MinSize: Size{Width: 440}, Layout: VBox{}, DefaultButton: &ok, CancelButton: &cancel, Children: children}).Run(u.mw)
	if err != nil {
		u.error(err)
	} else if choice == walk.DlgCmdOK {
		if len(selected) > 0 {
			u.exportFormats = append([]string(nil), selected...)
			u.exportVertical = portrait
		}
		req := map[string]any{"action": "export", "formats": selected, "vertical": portrait}
		if requested > 0 {
			u.longMinutes = requested
			req["long_minutes"] = requested
		}
		u.saveUserOptions()
		u.operate(req)
	}
}

func (u *desk) stage(s string) string {
	labels := map[string][2]string{
		"probe":      {"Lendo vídeo", "Reading recording"},
		"install":    {"Preparando ferramentas pela primeira vez", "Preparing tools for first use"},
		"extract":    {"Extraindo áudio", "Extracting audio"},
		"transcribe": {"Transcrevendo", "Transcribing"},
		"audio":      {"Analisando áudio", "Analyzing audio"},
		"visual":     {"Analisando imagem", "Analyzing video"},
		"facecam":    {"Analisando facecam", "Analyzing facecam"},
		"chat":       {"Lendo chat", "Reading chat"},
		"rank":       {"Selecionando destaques", "Ranking highlights"},
		"judge":      {"Avaliando com IA", "Scoring with AI"},
		"export":     {"Exportando", "Exporting"},
		"render":     {"Gerando vídeos", "Rendering videos"},
		"preview":    {"Preparando prévia", "Preparing preview"},
	}
	if label, ok := labels[s]; ok {
		return u.t(label[0], label[1])
	}
	return s
}

func (u *desk) stopOperation() {
	if u.cancelPath != "" {
		_ = os.WriteFile(u.cancelPath, nil, 0600)
	}
	u.stop.SetEnabled(false)
	u.status.SetText(u.t("Parando…", "Stopping…"))
	if u.stopTimer != nil {
		u.stopTimer.Stop()
		u.stopTimer = nil
	}
	cancel := u.cancelTask
	if cancel != nil {
		delay := 1500 * time.Millisecond
		if u.activeAction == "preview" {
			delay = 300 * time.Millisecond
		}
		u.stopTimer = time.AfterFunc(delay, func() {
			cancel()
		})
	}
}

func (u *desk) operate(req map[string]any) {
	if u.busy {
		return
	}
	tmp, err := os.MkdirTemp("", "vodcut-task-")
	if err != nil {
		u.error(err)
		return
	}
	u.cancelPath = filepath.Join(tmp, "cancel")
	req["project"], req["run"], req["cancel"] = u.project.Project, u.project.Run, u.cancelPath
	action, _ := req["action"].(string)
	if action == "analyze" {
		u.shorts.close()
	}
	var activeClip Clip
	if c := u.clip(); c != nil {
		activeClip = *c
	}
	ctx, cancel := context.WithCancel(context.Background())
	u.cancelTask = cancel
	u.activeAction = action
	u.busy = true
	u.controls()
	u.stop.SetEnabled(true)
	u.progress.SetValue(0)
	u.status.SetText(u.t("Processando…", "Processing…"))
	go func() {
		defer cancel()
		defer os.RemoveAll(tmp)
		result, err := runWorker(ctx, req, func(stage string, p int) {
			u.mw.Synchronize(func() {
				if !u.stop.Enabled() {
					if stage == "install" {
						cancel()
					}
					return
				}
				u.status.SetText(fmt.Sprintf("%s   %d%%", u.stage(stage), p))
				u.progress.SetValue(p)
			})
		})
		var project Review
		reload := err == nil && (action == "edit" || action == "analyze" || action == "bulk_status")
		if reload {
			project, err = lastReview()
		}
		u.mw.Synchronize(func() {
			if u.stopTimer != nil {
				u.stopTimer.Stop()
				u.stopTimer = nil
			}
			u.cancelTask = nil
			u.activeAction = ""
			u.busy = false
			advance := u.advanceAfterEdit
			focusQueue := u.advanceFocusQueue
			prevIdx := u.index
			u.advanceAfterEdit = false
			u.advanceFocusQueue = false
			u.controls()
			if err != nil {
				if errors.Is(err, context.Canceled) || strings.Contains(err.Error(), "Cancelado") {
					u.status.SetText(u.t("Processamento cancelado.", "Processing cancelled."))
					return
				}
				u.status.SetText(u.t("O processamento foi interrompido.", "Processing stopped."))
				u.error(err)
				return
			}
			if reload {
				u.project = project
				if action == "analyze" {
					u.populating = true
					u.index = 0
					u.filterCat = "all"
					u.filterStatus = "all"
					if u.catFilter != nil {
						_ = u.catFilter.SetCurrentIndex(0)
					}
					if u.statusFilter != nil {
						_ = u.statusFilter.SetCurrentIndex(0)
					}
					u.populating = false
				} else if action == "edit" && advance {
					u.index = u.nextPendingVisibleIndex(prevIdx)
				}
				u.populate()
				if focusQueue && u.queue != nil {
					_ = u.queue.SetFocus()
				}
				if action == "analyze" && project.Meta.AIUnavailable {
					u.status.SetText(u.t("IA indisponível. Os cortes estão prontos com a análise local.", "AI unavailable. Your clips are ready using local analysis."))
				}
				return
			}
			u.status.SetText(u.t("Concluído.", "Completed."))
			if action == "preview" {
				var prevRes PreviewResult
				if jerr := json.Unmarshal([]byte(result), &prevRes); jerr != nil || prevRes.Path == "" {
					prevRes = PreviewResult{Path: result, PreviewStart: activeClip.Start, PreviewEnd: activeClip.End}
				}
				u.playPreview(prevRes, activeClip)
				return
			}
			if walk.MsgBox(u.mw, title, u.t("Exportação concluída. Abrir a pasta?", "Export complete. Open the folder?")+"\n\n"+result, walk.MsgBoxYesNo|walk.MsgBoxIconInformation) == walk.DlgCmdYes {
				u.openFile(result)
			}
		})
	}()
}

func (u *desk) openFile(path string) {
	if err := windows.ShellExecute(windows.Handle(u.mw.Handle()), nil, syscall.StringToUTF16Ptr(path), nil, nil, 1); err != nil {
		u.error(err)
	}
}
