import Ionicons from "@expo/vector-icons/Ionicons"
import * as DocumentPicker from "expo-document-picker"
import { useFocusEffect } from "expo-router"
import { common, createLowlight } from "lowlight"
import { useCallback, useRef, useState } from "react"
import { ActivityIndicator, Alert, Platform, Pressable, ScrollView, Text, TextInput, View } from "react-native"
import { GestureHandlerRootView } from "react-native-gesture-handler"
import Markdown, { MarkdownIt } from "react-native-markdown-display"
import { SafeAreaView } from "react-native-safe-area-context"
import { SvgXml } from "react-native-svg"

import { GlassButton, GlassCard, GlassCircleButton } from "@/components/glass-card"
import { GradientBackground } from "@/components/gradient-background"
import { SortableSection } from "@/components/sortable-section"
import { ThemedText } from "@/components/themed-text"
import { BottomTabGap, Fonts } from "@/constants/theme"
import { useI18n } from "@/hooks/use-i18n"
import { useProfile } from "@/hooks/use-profile"
import { useTheme } from "@/hooks/use-theme"
import { examsApi, generateExamQuestions } from "@/lib/api"

const card = { padding: 16, gap: 12 }
const QUESTION_KINDS = ["multiple_choice", "multi_select", "true_false", "short_answer"]
const KIND_LABELS = {
  multiple_choice: "examKindSingle", multi_select: "examKindMulti",
  true_false: "examKindTrueFalse", short_answer: "examKindTyped",
}
const row = { flexDirection: "row", flexWrap: "wrap", gap: 8, alignItems: "center" }
const examMarkdown = MarkdownIt({ breaks: true }).disable(["link", "image"])
const codeHighlighter = createLowlight(common)
const tokenColors = {
  "hljs-keyword": "#C792EA",
  "hljs-selector-tag": "#C792EA",
  "hljs-string": "#C3E88D",
  "hljs-regexp": "#C3E88D",
  "hljs-number": "#F78C6C",
  "hljs-literal": "#F78C6C",
  "hljs-comment": "#A6B1B8",
  "hljs-title": "#82AAFF",
  "hljs-built_in": "#82AAFF",
  "hljs-type": "#FFCB6B",
  "hljs-attr": "#FFCB6B",
  "hljs-attribute": "#FFCB6B",
  "hljs-meta": "#89DDFF",
  "hljs-operator": "#89DDFF",
}

function renderCodeTokens(nodes) {
  return nodes.map((node, index) => {
    if (node.type === "text") return node.value
    const color = node.properties.className?.map((name) => tokenColors[name]).find(Boolean)
    return <Text key={index} style={color ? { color } : undefined}>{renderCodeTokens(node.children)}</Text>
  })
}

function ExamText({ children, color, bold = false }) {
  const theme = useTheme()
  const codeStyle = { color: theme.text, backgroundColor: theme.backgroundSelected,
    fontFamily: Fonts.mono, fontSize: 13, borderRadius: 8 }
  const codeBlock = (node) => {
    const code = node.content.replace(/\n$/, "")
    const language = (node.sourceInfo ?? "").trim().split(/\s+/)[0].toLowerCase()
    const content = codeHighlighter.registered(language)
      ? renderCodeTokens(codeHighlighter.highlight(language, code).children) : code
    return <ScrollView key={node.key} horizontal nestedScrollEnabled
      style={{ backgroundColor: theme.backgroundSelected, borderRadius: 8 }}
      contentContainerStyle={{ padding: 10 }}>
      <ThemedText style={{ fontFamily: Fonts.mono, fontSize: 13 }}>{content}</ThemedText>
    </ScrollView>
  }
  return <Markdown markdownit={examMarkdown} rules={{ fence: codeBlock, code_block: codeBlock }} style={{
    body: { color: color ?? theme.text, fontSize: 14, fontWeight: bold ? "700" : "500" },
    paragraph: { marginTop: 0, marginBottom: 4 },
    code_inline: { ...codeStyle, color: "#C792EA", borderWidth: 0, padding: 2 },
    blockquote: { backgroundColor: theme.backgroundSelected, borderColor: theme.glassBorder },
    table: { borderColor: theme.border }, tr: { borderColor: theme.border },
  }}>{children}</Markdown>
}

function currentAcademicYear() {
  const now = new Date()
  return now.getUTCFullYear() - (now.getUTCMonth() < 8 ? 1 : 0)
}

function Button({ title, onPress, disabled, danger, primary, success, alignStart }) {
  const theme = useTheme()
  const color = danger ? theme.error : success ? theme.success : primary ? theme.primary : undefined
  return (
    <GlassButton onPress={onPress} disabled={disabled} tint={color}>
      <ThemedText type="smallBold" style={{ color: color ?? theme.text,
        textAlign: alignStart ? "left" : "center" }}>{title}</ThemedText>
    </GlassButton>
  )
}

function Field({ value, onChangeText, placeholder, label, secureTextEntry, keyboardType, multiline, editable = true, maxLength, statusColor, code = false }) {
  const theme = useTheme()
  return <TextInput value={value} onChangeText={onChangeText} placeholder={placeholder}
    placeholderTextColor={theme.textSecondary} secureTextEntry={secureTextEntry} keyboardType={keyboardType}
    multiline={multiline} editable={editable} maxLength={maxLength} accessibilityLabel={label ?? placeholder}
    autoCapitalize={code ? "none" : undefined} autoCorrect={code ? false : undefined}
    style={{ color: theme.text, backgroundColor: theme.glass, borderWidth: 1, borderColor: statusColor ?? theme.glassBorder, borderRadius: 16, padding: 16, minHeight: 48, ...(code ? { fontFamily: Fonts.mono } : {}) }} />
}

function Choice({ title, selected, onPress, disabled }) {
  const theme = useTheme()
  return (
    <GlassButton accessibilityRole="radio" accessibilityState={{ checked: selected }}
      onPress={onPress} disabled={disabled} tint={selected ? theme.primary : undefined}>
      <ThemedText type="smallBold" style={{ color: selected ? theme.primary : theme.text }}>{title}</ThemedText>
    </GlassButton>
  )
}

function StudyChoice({ title, selected, result, reviewed, multiple, disabled, onPress, t }) {
  const theme = useTheme()
  const color = result === "correct" ? theme.success : result === "incorrect" ? theme.error : selected ? theme.primary : undefined
  const status = result === "correct" ? t("examCorrectAnswer") : result === "incorrect" ? t("examWrongAnswer") : null
  return <GlassButton accessibilityRole={multiple ? "checkbox" : "radio"}
    accessibilityState={{ checked: selected }} onPress={onPress} disabled={disabled} tint={color}
    style={reviewed ? { opacity: 1 } : undefined}>
    <View style={{ flexDirection: "row", gap: 10, alignItems: "flex-start" }}>
      <Ionicons name={multiple ? (selected ? "checkbox" : "square-outline")
        : result === "correct" ? "checkmark-circle" : result === "incorrect" ? "close-circle"
          : selected ? "radio-button-on" : "radio-button-off"} size={20} color={color ?? theme.textSecondary} />
      <View style={{ flex: 1, gap: 4 }}>
        <ExamText bold>{title}</ExamText>
        {(status || (reviewed && selected)) && <ThemedText type="small" style={{ color: color ?? theme.text }}>
          {selected ? `${t("examYourAnswer")}${status ? " · " : ""}` : ""}{status}
        </ThemedText>}
      </View>
    </View>
  </GlassButton>
}

function Diagram({ xml }) {
  if (!xml) return null
  return (
    <View style={{ backgroundColor: "#FFFFFF", borderRadius: 12, padding: 8, alignItems: "center" }}>
      <SvgXml xml={xml} width="100%" height={200} />
    </View>
  )
}

function ProgressBar({ passed, total, label }) {
  const theme = useTheme()
  return (
    <View accessibilityRole="progressbar" accessibilityLabel={label}
      accessibilityValue={{ min: 0, max: total || 1, now: passed }}
      style={{ height: 6, backgroundColor: theme.backgroundSelected, borderRadius: 3, overflow: "hidden" }}>
      <View style={{ height: 6, width: `${total ? (100 * passed) / total : 0}%`, backgroundColor: theme.success, borderRadius: 3 }} />
    </View>
  )
}

function confirmAction(message, action, t) {
  if (Platform.OS === "web") {
    if (window.confirm(message)) action()
  } else {
    Alert.alert(message, undefined, [
      { text: t("cancel"), style: "cancel" },
      { text: t("examContinue"), style: "destructive", onPress: action },
    ])
  }
}

export default function ExamsScreen() {
  const { profile } = useProfile()
  return <ExamsContent key={JSON.stringify([profile?.userId, profile?.institution, profile?.program])} profile={profile} />
}

function ExamsContent({ profile }) {
  const { t } = useI18n()
  const theme = useTheme()
  const userId = profile?.userId
  const canManage = ["admin", "moderator"].includes(profile?.role)
  const [manage, setManage] = useState(false)
  const [classes, setClasses] = useState([])
  const [programs, setPrograms] = useState([])
  const [classesLoading, setClassesLoading] = useState(false)
  const [classesLoaded, setClassesLoaded] = useState(false)
  const classesRequest = useRef(0)
  const [selectedClass, setSelectedClass] = useState(null)
  const [selectedPack, setSelectedPack] = useState(null)
  const [packs, setPacks] = useState([])
  const [questions, setQuestions] = useState([])
  const [reviewDirty, setReviewDirty] = useState(false)
  const [questionIndex, setQuestionIndex] = useState(0)
  const [answer, setAnswer] = useState(null)
  const [showAnswer, setShowAnswer] = useState(false)
  const [busy, setBusy] = useState(false)
  const running = useRef(false)
  const [error, setError] = useState("")
  const [className, setClassName] = useState("")
  const [year, setYear] = useState(1)
  const [term, setTerm] = useState(1)
  const [academicYear, setAcademicYear] = useState(() => String(currentAcademicYear()))
  const [showClassForm, setShowClassForm] = useState(false)
  const [packName, setPackName] = useState("")
  const [password, setPassword] = useState("")
  const [genTotal, setGenTotal] = useState("10")
  const [genKinds, setGenKinds] = useState(QUESTION_KINDS)
  const [instructions, setInstructions] = useState("")
  const [diagrams, setDiagrams] = useState(true)
  const [removedIds, setRemovedIds] = useState([])
  const [picked, setPicked] = useState([])
  const [typed, setTyped] = useState("")
  const [files, setFiles] = useState([])

  const loadClasses = useCallback(async () => {
    if (!userId) return
    const request = ++classesRequest.current
    setClassesLoading(true)
    setError("")
    try {
      const [nextClasses, nextPrograms] = await Promise.all([
        examsApi.classes(userId, manage),
        manage ? examsApi.programs(userId) : Promise.resolve([]),
      ])
      if (request !== classesRequest.current) return
      setClasses(nextClasses)
      setPrograms(nextPrograms)
      setClassesLoaded(true)
    } catch (err) {
      if (request !== classesRequest.current) return
      setClassesLoaded(false)
      setError(err.message ?? t("examError"))
    } finally {
      if (request === classesRequest.current) setClassesLoading(false)
    }
  }, [userId, manage, t])

  useFocusEffect(useCallback(() => {
    if (!selectedClass) void loadClasses()
    return () => { classesRequest.current += 1 }
  }, [loadClasses, selectedClass]))

  const run = async (action) => {
    if (running.current) return
    running.current = true
    setBusy(true)
    setError("")
    try {
      await action()
    } catch (err) {
      setError(err.message ?? t("examError"))
    } finally {
      running.current = false
      setBusy(false)
    }
  }

  const openClass = (cls) => run(async () => {
    const data = await examsApi.packs(userId, cls.id, manage)
    setPacks(data)
    setSelectedClass(cls)
    setSelectedPack(null)
    setAcademicYear(String(cls.academic_year_start ?? currentAcademicYear()))
  })

  const openPack = (pack) => run(async () => {
    const data = await examsApi.questions(userId, pack.id, manage)
    setQuestions(data)
    setReviewDirty(false)
    setRemovedIds([])
    setSelectedPack(pack)
    setQuestionIndex(Math.max(0, data.findIndex((question) => !question.passed)))
    resetAnswer()
  })

  const reloadPacks = async () => setPacks(await examsApi.packs(userId, selectedClass.id, manage))
  const reloadQuestions = async () => {
    setQuestions(await examsApi.questions(userId, selectedPack.id, manage))
    setReviewDirty(false)
    setRemovedIds([])
  }
  const reorderPacks = (next) => {
    const previous = packs
    setPacks(next)
    void run(async () => {
      try {
        await examsApi.reorderPacks(userId, selectedClass.id, next.map((pack) => pack.id))
      } catch (err) {
        setPacks(previous)
        await reloadPacks().catch(() => {})
        throw err
      }
    })
  }
  const resetAnswer = () => {
    setAnswer(null)
    setShowAnswer(false)
    setPicked([])
    setTyped("")
  }

  const updateQuestion = (index, field, value) => {
    setReviewDirty(true)
    setQuestions((current) => current.map((item, i) => i === index ? { ...item, [field]: value } : item))
  }
  const updateChoice = (index, choiceIndex, value) => {
    setReviewDirty(true)
    setQuestions((current) => current.map((item, i) => i === index
      ? { ...item, choices: item.choices.map((choice, j) => j === choiceIndex ? value : choice) } : item))
  }
  const addChoice = (index) => {
    setReviewDirty(true)
    setQuestions((current) => current.map((item, i) => i === index && item.choices.length < 6
      ? { ...item, choices: [...item.choices, ""] } : item))
  }
  const removeChoice = (index, choiceIndex) => {
    setReviewDirty(true)
    setQuestions((current) => current.map((item, i) => {
      const min = item.kind === "multi_select" ? 3 : 2
      if (i !== index || item.choices.length <= min) return item
      const shift = (value) => value > choiceIndex ? value - 1 : value
      const correct = (item.correct_indexes ?? []).filter((value) => value !== choiceIndex).map(shift)
      return { ...item, choices: item.choices.filter((_, j) => j !== choiceIndex),
        correct_index: item.correct_index === choiceIndex ? 0 : shift(item.correct_index),
        correct_indexes: item.kind === "multi_select" && !correct.length ? [0] : correct }
    }))
  }
  const changeKind = (index, kind) => {
    setReviewDirty(true)
    setQuestions((current) => current.map((item, i) => {
      if (i !== index || item.kind === kind) return item
      const choices = kind === "true_false" ? ["True", "False"]
        : kind === "short_answer" ? []
        : item.choices.length >= (kind === "multi_select" ? 3 : 2) && item.kind !== "true_false" ? item.choices
        : kind === "multi_select" ? ["", "", ""] : ["", ""]
      return { ...item, kind, choices, correct_index: 0, correct_indexes: kind === "multi_select" ? [0] : [],
        accepted_answers: kind === "short_answer" ? (item.accepted_answers?.length ? item.accepted_answers : [""]) : [] }
    }))
  }
  const toggleCorrect = (index, choiceIndex) => {
    const current = questions[index].correct_indexes ?? []
    updateQuestion(index, "correct_indexes", current.includes(choiceIndex)
      ? current.filter((value) => value !== choiceIndex) : [...current, choiceIndex].sort())
  }
  const addQuestion = () => {
    setReviewDirty(true)
    setQuestions((current) => [...current, { _key: `new-${Date.now()}-${current.length}`, prompt: "", kind: "multiple_choice",
      difficulty: "medium", choices: ["", ""], correct_index: 0, correct_indexes: [], accepted_answers: [],
      diagram_svg: null, explanation: "" }])
  }
  const removeQuestion = (index) => {
    setReviewDirty(true)
    const item = questions[index]
    if (item.id != null) setRemovedIds((current) => [...current, item.id])
    setQuestions((current) => current.filter((_, i) => i !== index))
  }
  const submitAnswer = (body) => run(async () => {
    const result = await examsApi.answer(userId, questions[questionIndex].id, body)
    setAnswer({ ...result, submitted: body })
    if (result.correct) {
      setQuestions((current) => current.map((item, index) => index === questionIndex ? { ...item, passed: true } : item))
    }
  })

  const generationTotal = Number(genTotal)
  const validGeneration = Number.isInteger(generationTotal) && generationTotal >= 1 && generationTotal <= 30 && genKinds.length > 0
  const startGeneration = () => confirmAction(t("examGenerateWarning"), () => run(async () => {
    await generateExamQuestions(userId, selectedPack.id, password, {
      total: generationTotal, kinds: genKinds, instructions, diagrams,
    }, files)
    setPassword("")
    setFiles([])
    await reloadQuestions()
  }), t)

  const selectedQuestion = questions[questionIndex]
  const complete = questions.length > 0 && questions.every((question) => question.passed)
  const selectedProgram = programs.find((program) => program.selected)
  const missingSelectionSupport = programs.length > 0 && programs.every((program) => typeof program.selected !== "boolean")
  const validDuration = Number.isInteger(selectedProgram?.duration_years) && selectedProgram.duration_years > 0
  const yearCount = validDuration ? Math.min(selectedProgram.duration_years, 20) : 0
  const visibleClasses = manage ? classes.filter((cls) => cls.program_id === selectedProgram?.id) : classes
  const validAcademicYear = /^\d{4}$/.test(academicYear) && Number(academicYear) >= 1900 && Number(academicYear) <= 9998
  const canCreateClass = !!selectedProgram && year >= 1 && year <= yearCount &&
    (term === 1 || term === 2) && !!className.trim() && validAcademicYear && selectedProgram.academic_year_supported === true

  const goBack = () => {
    const leave = () => {
      setError("")
      if (selectedPack) {
        setSelectedPack(null)
        setReviewDirty(false)
        void run(reloadPacks)
      } else {
        setSelectedClass(null)
      }
    }
    if (reviewDirty) confirmAction(t("examDiscardChanges"), leave, t)
    else leave()
  }

  return (
    <GestureHandlerRootView style={{ flex: 1 }}>
      <GradientBackground />
      <SafeAreaView style={{ flex: 1 }} edges={["top"]}>
        <View style={{ width: "100%", maxWidth: 800, alignSelf: "center", flexDirection: "row", flexWrap: "wrap",
          alignItems: "center", gap: 12, paddingHorizontal: 24, paddingTop: 8, paddingBottom: 8 }}>
            {selectedClass && <GlassCircleButton onPress={goBack} disabled={busy}
              icon={Platform.OS === "ios" ? "chevron-back" : "arrow-back"} accessibilityLabel={t("examBack")} />}
            <ThemedText type="subtitle" numberOfLines={1} style={{ flexGrow: 1, flexShrink: 1, minWidth: selectedClass ? 0 : 120 }}>
              {selectedPack?.name ?? selectedClass?.name ?? t("exams")}
            </ThemedText>
            {canManage && !selectedClass && <View style={{ marginLeft: "auto", maxWidth: "100%" }}>
              <Button title={t(manage ? "examStudy" : "examManage")} disabled={busy}
              onPress={() => {
                classesRequest.current += 1
                setClassesLoaded(false)
                setError("")
                setShowClassForm(false)
                setAcademicYear(String(currentAcademicYear()))
                setManage(!manage)
              }} />
            </View>}
        </View>
        <ScrollView key={`${manage}-${selectedClass?.id ?? ""}-${selectedPack?.id ?? ""}`}
          keyboardShouldPersistTaps="handled"
          contentContainerStyle={{ paddingHorizontal: 24, paddingTop: 16, paddingBottom: BottomTabGap,
            gap: 16, width: "100%", maxWidth: 800, alignSelf: "center" }}>
          {error ? <ThemedText style={{ color: theme.error }}>{error}</ThemedText> : null}
          {busy && <ActivityIndicator color={theme.primary} />}

          {!selectedClass && <>
            {classesLoading ? <View style={row}><ActivityIndicator color={theme.primary} /><ThemedText>{t("loading")}</ThemedText></View> : null}
            {!classesLoading && !classesLoaded && error ? <Button title={t("retry")} onPress={() => void loadClasses()} /> : null}
            {!classesLoading && classesLoaded && <>
              {manage && <>
                {selectedProgram
                  ? <ThemedText type="smallBold">{selectedProgram.institution} · {selectedProgram.name}</ThemedText>
                  : <ThemedText themeColor="textSecondary">{t(missingSelectionSupport
                    ? "examBackendUpdateRequired"
                    : profile?.role === "admin" ? "examAdminProgramUnavailable" : "examSelectedProgramUnavailable")}</ThemedText>}
              </>}
              {manage && selectedProgram && selectedProgram.academic_year_supported !== true &&
                <ThemedText style={{ color: theme.error }}>{t("examBackendUpdateRequired")}</ThemedText>}
              {(!manage || selectedProgram) && <>
                <View style={{ ...row, justifyContent: "space-between" }}>
                  <ThemedText type="smallBold">{t("examClasses")}</ThemedText>
                  {manage && !showClassForm && <Button title={t("examAddClass")} disabled={busy}
                    onPress={() => setShowClassForm(true)} />}
                </View>
                {manage && showClassForm && <GlassCard style={card}>
                  <ThemedText type="smallBold">{t("examAddClass")}</ThemedText>
                  <ThemedText type="small" themeColor="textSecondary">{selectedProgram.institution} · {selectedProgram.name}</ThemedText>
                  <ThemedText type="small">{t("examClassName")}</ThemedText>
                  <Field value={className} onChangeText={(value) => { setClassName(value); setError("") }}
                    placeholder={t("examClassName")} maxLength={200} editable={!busy} />
                  <ThemedText type="small">{t("examStudyYear")}</ThemedText>
                  {!validDuration ? <ThemedText style={{ color: theme.error }}>{t("examInvalidDuration")}</ThemedText> : null}
                  <View style={row} accessibilityRole="radiogroup">
                    {Array.from({ length: yearCount }, (_, index) => index + 1).map((value) =>
                      <Choice key={value} title={t("yearLabel", { n: value })} selected={year === value}
                        disabled={busy} onPress={() => { setYear(value); setError("") }} />)}
                  </View>
                  <ThemedText type="small">{t("examTermHeading")}</ThemedText>
                  <View style={row} accessibilityRole="radiogroup">
                    {[1, 2].map((value) => <Choice key={value} title={t("examTermChoice", { term: value })}
                      selected={term === value} disabled={busy} onPress={() => { setTerm(value); setError("") }} />)}
                  </View>
                  <ThemedText type="small">{t("examAcademicYear")}</ThemedText>
                  <Field value={academicYear} onChangeText={setAcademicYear} label={t("examAcademicYear")}
                    placeholder="2026" keyboardType="number-pad" maxLength={4} editable={!busy} />
                  <ThemedText type="small" themeColor="textSecondary">{validAcademicYear
                    ? `${academicYear}–${Number(academicYear) + 1}` : t("examAcademicYearHelp")}</ThemedText>
                  <View style={row}>
                    <Button primary title={t("examCreate")} disabled={busy || !canCreateClass} onPress={() => run(async () => {
                      try {
                        await examsApi.createClass(userId, { program_id: selectedProgram.id, name: className.trim(), year, term,
                          academic_year_start: Number(academicYear) })
                      } catch (err) {
                        if (err.status === 409) throw new Error(t("examDuplicateClass"))
                        throw err
                      }
                      setClassName("")
                      setAcademicYear(String(currentAcademicYear()))
                      setShowClassForm(false)
                      setError("")
                      await loadClasses()
                    })} />
                    <Button title={t("cancel")} disabled={busy} onPress={() => {
                      setClassName("")
                      setAcademicYear(String(currentAcademicYear()))
                      setShowClassForm(false)
                      setError("")
                    }} />
                  </View>
                </GlassCard>}
                {visibleClasses.length === 0 && <ThemedText themeColor="textSecondary">{t("examNoClasses")}</ThemedText>}
                {visibleClasses.map((cls) => <GlassCard key={cls.id}>
                  <Pressable style={card} className="active:opacity-70" disabled={busy}
                    accessibilityRole="button" onPress={() => openClass(cls)}>
                    <View style={{ flexDirection: "row", alignItems: "center", gap: 12 }}>
                      <View style={{ width: 40, height: 40, borderRadius: 12, alignItems: "center",
                        justifyContent: "center", backgroundColor: theme.backgroundSelected }}>
                        <Ionicons name="book-outline" size={20} color={theme.primary} />
                      </View>
                      <View style={{ flex: 1, gap: 2 }}>
                        <ThemedText type="smallBold">{cls.name}</ThemedText>
                        <ThemedText type="small" themeColor="textSecondary">{t("examTerm", { year: cls.year, term: cls.term })}</ThemedText>
                      </View>
                      <Ionicons name="chevron-forward" size={18} color={theme.textSecondary} />
                    </View>
                    <View style={row}>
                      <View style={{ backgroundColor: theme.backgroundSelected, borderRadius: 8, paddingHorizontal: 8, paddingVertical: 2 }}>
                        <ThemedText type="small" style={{ color: cls.active ? theme.success : theme.textSecondary }}>
                          {t(cls.active ? "examActive" : "examInactive")}
                        </ThemedText>
                      </View>
                      {cls.academic_year_start != null && <ThemedText type="small" themeColor="textSecondary">
                        {cls.academic_year_start}–{cls.academic_year_start + 1}
                      </ThemedText>}
                    </View>
                    {!manage && <>
                      <ThemedText type="small" themeColor="textSecondary">{t("examProgress", { passed: cls.passed, total: cls.total })}</ThemedText>
                      <ProgressBar passed={cls.passed} total={cls.total} label={t("examProgress", { passed: cls.passed, total: cls.total })} />
                    </>}
                  </Pressable>
                </GlassCard>)}
              </>}
            </>}
          </>}

          {selectedClass && !selectedPack && <>
            <ThemedText type="small">{t("examTerm", { year: selectedClass.year, term: selectedClass.term })}
              {selectedClass.academic_year_start != null ? ` · ${selectedClass.academic_year_start}–${selectedClass.academic_year_start + 1}` : ""}</ThemedText>
            {packs.length === 0 && <ThemedText>{t("examNoPacks")}</ThemedText>}
            {manage && packs.length > 1 && <ThemedText type="small" themeColor="textSecondary">{t("examReorderHint")}</ThemedText>}
            <SortableSection items={packs} enabled={manage && packs.length > 1 && !busy} onReorder={reorderPacks}
              rowBackgroundColor={theme.backgroundElement} animateOnMount={false}
              renderItem={(pack) => <GlassCard key={pack.id}>
              <Pressable style={card}
                accessibilityRole="button" onPress={() => openPack(pack)}>
                <View style={{ flexDirection: "row", alignItems: "center", gap: 12 }}>
                  <View style={{ width: 40, height: 40, borderRadius: 12, alignItems: "center",
                    justifyContent: "center", backgroundColor: theme.backgroundSelected }}>
                    <Ionicons name="layers-outline" size={20} color={theme.primary} />
                  </View>
                  <View style={{ flex: 1, gap: 2 }}>
                    <ThemedText type="smallBold">{pack.name}</ThemedText>
                    <ThemedText type="small" themeColor="textSecondary">
                      {manage ? t(pack.published ? "examPublished" : "examDraft") : t("examProgress", { passed: pack.passed, total: pack.total })}
                    </ThemedText>
                  </View>
                  {manage && packs.length > 1 && <Ionicons name="reorder-three" size={22} color={theme.textSecondary} />}
                  <Ionicons name="chevron-forward" size={18} color={theme.textSecondary} />
                </View>
                {!manage && <ProgressBar passed={pack.passed} total={pack.total}
                  label={t("examProgress", { passed: pack.passed, total: pack.total })} />}
              </Pressable>
            </GlassCard>} />
            {manage && <GlassCard style={card}>
              <ThemedText type="smallBold">{t("examAddPack")}</ThemedText>
              <ThemedText type="small" themeColor="textSecondary">{t("examAddPackHelp")}</ThemedText>
              <ThemedText type="smallBold">{t("examPackNameLabel")}</ThemedText>
              <Field value={packName} onChangeText={setPackName} placeholder={t("examPackName")} />
              <Button primary title={t("examCreate")} disabled={busy || !packName.trim()} onPress={() => run(async () => {
                await examsApi.createPack(userId, selectedClass.id, { name: packName })
                setPackName("")
                await reloadPacks()
              })} />
            </GlassCard>}
            {manage && <GlassCard style={card}>
              <ThemedText type="small" themeColor="textSecondary">{t("examDeleteClass")}</ThemedText>
              <Button danger title={t("examDeleteClassButton")} disabled={busy} onPress={() => confirmAction(t("examDeleteClass"), () => run(async () => {
                await examsApi.deleteClass(userId, selectedClass.id)
                setSelectedClass(null)
              }), t)} />
            </GlassCard>}
          </>}

          {selectedPack && manage && <>
            <ThemedText>{t(selectedPack.published ? "examPublished" : "examDraft")}</ThemedText>
            {!selectedPack.published && <GlassCard style={card}>
              <ThemedText type="smallBold">{t("examGenerate")}</ThemedText>
              <ThemedText type="small">{t("examFilesHelp")}</ThemedText>
              <Button title={t("examPickFiles")} onPress={() => run(async () => {
                const result = await DocumentPicker.getDocumentAsync({ multiple: true, copyToCacheDirectory: true })
                if (!result.canceled) setFiles(result.assets)
              })} />
              {files.map((file, index) => <ThemedText type="small" key={`${file.name}-${index}`}>{file.name}</ThemedText>)}
              <ThemedText type="smallBold">{t("examPassword")}</ThemedText>
              <Field value={password} onChangeText={setPassword} placeholder={t("examPassword")} secureTextEntry />
              <ThemedText type="smallBold">{t("examQuestionCount")}</ThemedText>
              <Field value={genTotal} onChangeText={setGenTotal} placeholder="10" keyboardType="number-pad" maxLength={2} />
              <ThemedText type="smallBold">{t("examKinds")}</ThemedText>
              <ThemedText type="small" themeColor="textSecondary">{t("examKindsHelp")}</ThemedText>
              <View style={row}>
                {QUESTION_KINDS.map((kind) => <Choice key={kind} title={t(KIND_LABELS[kind])} selected={genKinds.includes(kind)}
                  onPress={() => setGenKinds((current) => current.includes(kind) ? current.filter((item) => item !== kind) : [...current, kind])} />)}
              </View>
              <ThemedText type="smallBold">{t("examInstructions")}</ThemedText>
              <Field value={instructions} onChangeText={setInstructions} placeholder={t("examInstructionsPlaceholder")}
                multiline maxLength={2000} />
              <Choice title={t("examDiagrams")} selected={diagrams} onPress={() => setDiagrams(!diagrams)} />
              <Button primary title={t("examGenerate")} disabled={busy || !password || !validGeneration || !files.length || files.length > 5} onPress={startGeneration} />
            </GlassCard>}
            <ThemedText type="smallBold">{t("examReview")}</ThemedText>
            {!selectedPack.published && <ThemedText type="small">{t("examReviewHint")}</ThemedText>}
            {!selectedPack.published && <ThemedText type="small" themeColor="textSecondary">{t("examFormattingHint")}</ThemedText>}
            {questions.length === 0 && <ThemedText>{t("examNoQuestions")}</ThemedText>}
            {questions.map((question, index) => <GlassCard style={card} key={question.id ?? question._key}>
              <ThemedText type="small" themeColor="textSecondary">{index + 1} · {t(KIND_LABELS[question.kind] ?? "examKindSingle")}</ThemedText>
              {!selectedPack.published && <View style={row}>
                {QUESTION_KINDS.map((kind) => <Choice key={kind} title={t(KIND_LABELS[kind])} selected={question.kind === kind}
                  onPress={() => changeKind(index, kind)} />)}
              </View>}
              <View style={row}>
                {["easy", "medium", "hard"].map((difficulty) => <Choice key={difficulty}
                  title={t(`exam${difficulty[0].toUpperCase()}${difficulty.slice(1)}`)} selected={question.difficulty === difficulty}
                  disabled={selectedPack.published} onPress={() => updateQuestion(index, "difficulty", difficulty)} />)}
              </View>
              <Field value={question.prompt} onChangeText={(value) => updateQuestion(index, "prompt", value)} placeholder={t("examPrompt")} multiline editable={!selectedPack.published} />
              <Diagram xml={question.diagram_svg} />
              {!!question.diagram_svg && !selectedPack.published && <Button title={t("examRemoveDiagram")}
                onPress={() => updateQuestion(index, "diagram_svg", null)} />}
              {question.kind === "short_answer" ? <>
                <ThemedText type="small" themeColor="textSecondary">{t("examAcceptedAnswers")}</ThemedText>
                <Field value={(question.accepted_answers ?? []).join("\n")} multiline editable={!selectedPack.published}
                  onChangeText={(value) => updateQuestion(index, "accepted_answers", value.split("\n"))}
                  placeholder={t("examAcceptedAnswers")} />
              </> : question.choices.map((choice, choiceIndex) => <View key={choiceIndex} style={row}>
                <Button title={(question.kind === "multi_select" ? (question.correct_indexes ?? []).includes(choiceIndex)
                  : question.correct_index === choiceIndex) ? "✓" : "○"} disabled={selectedPack.published}
                  onPress={() => question.kind === "multi_select" ? toggleCorrect(index, choiceIndex)
                    : updateQuestion(index, "correct_index", choiceIndex)} />
                <View style={{ flex: 1 }}><Field value={choice} onChangeText={(value) => updateChoice(index, choiceIndex, value)}
                  placeholder={t("examCorrectChoice")} multiline editable={!selectedPack.published && question.kind !== "true_false"} /></View>
                {!selectedPack.published && question.kind !== "true_false" &&
                  question.choices.length > (question.kind === "multi_select" ? 3 : 2) &&
                  <Button danger title="✕" onPress={() => removeChoice(index, choiceIndex)} />}
              </View>)}
              {!selectedPack.published && question.kind !== "short_answer" && question.kind !== "true_false" &&
                question.choices.length < 6 && <Button title={t("examAddChoice")} onPress={() => addChoice(index)} />}
              <Field value={question.explanation} onChangeText={(value) => updateQuestion(index, "explanation", value)} placeholder={t("examExplanation")} multiline editable={!selectedPack.published} />
              {!selectedPack.published && <Button danger title={t("examRemoveQuestion")} onPress={() => removeQuestion(index)} />}
            </GlassCard>)}
            {!selectedPack.published && questions.length < 30 && <Button title={t("examAddQuestion")} onPress={addQuestion} />}
            {!selectedPack.published && (questions.length > 0 || removedIds.length > 0) && <Button primary title={t("examSaveQuestions")} disabled={busy} onPress={() => run(async () => {
              await examsApi.replaceQuestions(userId, selectedPack.id, questions.map(({ id, prompt, kind, difficulty, choices, correct_index, correct_indexes, accepted_answers, diagram_svg, explanation }) =>
                              ({ id, prompt, kind, difficulty, choices, correct_index, correct_indexes,
                                accepted_answers: (accepted_answers ?? []).filter((answer) => answer.trim()), diagram_svg, explanation })), removedIds)
              await reloadQuestions()
            })} />}
            <Button primary={!selectedPack.published} title={t(selectedPack.published ? "examUnpublish" : "examPublish")} disabled={busy || !questions.length || reviewDirty} onPress={() => run(async () => {
              const next = await examsApi.publish(userId, selectedPack.id, !selectedPack.published)
              setSelectedPack(next)
            })} />
            <Button danger title={t("delete")} onPress={() => confirmAction(t("examDeletePack"), () => run(async () => {
              await examsApi.deletePack(userId, selectedPack.id)
              setSelectedPack(null)
              await reloadPacks()
            }), t)} />
          </>}

          {selectedPack && !manage && <>
            {complete && <GlassCard style={{ ...card, alignItems: "center", borderColor: theme.success }}>
              <Ionicons name="trophy" size={60} color={theme.warning} />
              <ThemedText type="subtitle">{t("examComplete")}</ThemedText>
              <ThemedText>{t("examCompleteHint")}</ThemedText>
            </GlassCard>}
            {!selectedQuestion ? <ThemedText>{t("examNoQuestions")}</ThemedText> : <GlassCard style={card}>
              <ThemedText type="small" themeColor="textSecondary">{questionIndex + 1} / {questions.length} · {selectedQuestion.difficulty}</ThemedText>
              <ExamText bold>{selectedQuestion.prompt}</ExamText>
              <Diagram xml={selectedQuestion.diagram_svg} />
              {selectedQuestion.kind === "short_answer" ? <>
                <Field code value={typed} onChangeText={setTyped} placeholder={t("examTypeAnswer")} editable={!busy && !answer}
                  statusColor={answer ? (answer.correct ? theme.success : theme.error) : undefined} maxLength={500} />
                <Button primary title={t("examCheck")} disabled={busy || !!answer || !typed.trim()}
                  onPress={() => submitAnswer({ text: typed })} />
              </> : selectedQuestion.kind === "multi_select" ? <>
                <ThemedText type="small" themeColor="textSecondary">{t("examSelectAll")}</ThemedText>
                {selectedQuestion.choices.map((choice, index) => {
                  const selected = answer ? answer.submitted.choice_indexes.includes(index) : picked.includes(index)
                  const result = answer?.correct && selected ? "correct" : null
                  return <StudyChoice key={index} title={choice} selected={selected} result={result} reviewed={!!answer} multiple t={t}
                    disabled={busy || !!answer}
                    onPress={() => setPicked((current) => current.includes(index) ? current.filter((value) => value !== index) : [...current, index])} />
                })}
                <Button primary title={t("examCheck")} disabled={busy || !!answer || picked.length === 0}
                  onPress={() => submitAnswer({ choice_indexes: picked })} />
              </> : selectedQuestion.choices.map((choice, index) => {
                const selected = answer?.submitted.choice_index === index
                const result = answer && selected ? (answer.correct ? "correct" : "incorrect") : null
                return <StudyChoice key={index} title={choice} selected={selected} result={result} reviewed={!!answer} t={t}
                  disabled={busy || !!answer} onPress={() => submitAnswer({ choice_index: index })} />
              })}
              {answer && <>
                <ThemedText style={{ color: answer.correct ? theme.success : theme.error }}>
                  {t(answer.correct ? "examCorrect" : "examIncorrect")}
                </ThemedText>
                {!answer.correct && !showAnswer && <Button title={t("examShowAnswer")} onPress={() => setShowAnswer(true)} />}
                {!answer.correct && showAnswer && <>
                  <ThemedText type="smallBold">{t("examCorrectAnswer")}</ThemedText>
                  {(selectedQuestion.kind === "short_answer" ? answer.accepted_answers
                    : selectedQuestion.kind === "multi_select" ? answer.correct_indexes.map((index) => selectedQuestion.choices[index])
                      : [selectedQuestion.choices[answer.correct_index]]).map((text, index) =>
                    <ExamText key={index}>{text}</ExamText>)}
                </>}
                {(answer.correct || showAnswer) && <ExamText>{answer.explanation}</ExamText>}
                <Button primary title={t(answer.correct ? "examContinue" : "examTryAgain")} onPress={() => {
                  if (answer.correct && questionIndex < questions.length - 1) setQuestionIndex(questionIndex + 1)
                  resetAnswer()
                }} />
              </>}
              <View style={row}>
                {questions.map((question, index) => <Button key={question.id}
                  title={`${question.passed ? "✓" : ""}${index + 1}`}
                  disabled={busy} success={question.passed}
                  onPress={() => { setQuestionIndex(index); resetAnswer() }} />)}
              </View>
            </GlassCard>}
          </>}
        </ScrollView>
      </SafeAreaView>
    </GestureHandlerRootView>
  )
}
