import Ionicons from "@expo/vector-icons/Ionicons"
import * as DocumentPicker from "expo-document-picker"
import { useFocusEffect } from "expo-router"
import { useCallback, useRef, useState } from "react"
import { ActivityIndicator, Alert, Platform, Pressable, ScrollView, TextInput, View } from "react-native"
import { SafeAreaView } from "react-native-safe-area-context"

import { GradientBackground } from "@/components/gradient-background"
import { ThemedText } from "@/components/themed-text"
import { BottomTabGap } from "@/constants/theme"
import { useI18n } from "@/hooks/use-i18n"
import { useProfile } from "@/hooks/use-profile"
import { examsApi, generateExamQuestions } from "@/lib/api"

const card = { backgroundColor: "#171a1d", borderColor: "#30343a", borderWidth: 1, borderRadius: 18, padding: 16, gap: 10 }
const input = { color: "#f2f0ea", backgroundColor: "#22262a", borderRadius: 10, padding: 12, minHeight: 44 }
const row = { flexDirection: "row", flexWrap: "wrap", gap: 8, alignItems: "center" }

function currentAcademicYear() {
  const now = new Date()
  return now.getUTCFullYear() - (now.getUTCMonth() < 8 ? 1 : 0)
}

function Button({ title, onPress, disabled, danger }) {
  return (
    <Pressable onPress={onPress} disabled={disabled} accessibilityRole="button" accessibilityState={{ disabled: !!disabled }}
      style={{ backgroundColor: danger ? "#66353c" : "#343b41", borderRadius: 12, padding: 12, opacity: disabled ? 0.5 : 1 }}>
      <ThemedText>{title}</ThemedText>
    </Pressable>
  )
}

function Field({ value, onChangeText, placeholder, label, secureTextEntry, keyboardType, multiline, editable = true, maxLength }) {
  return <TextInput value={value} onChangeText={onChangeText} placeholder={placeholder}
    placeholderTextColor="#a5a9ae" secureTextEntry={secureTextEntry} keyboardType={keyboardType}
    multiline={multiline} editable={editable} maxLength={maxLength} style={input} accessibilityLabel={label ?? placeholder} />
}

function Choice({ title, selected, onPress, disabled }) {
  return (
    <Pressable accessibilityRole="radio" accessibilityState={{ checked: selected, disabled: !!disabled }}
      onPress={onPress} disabled={disabled}
      style={{ backgroundColor: selected ? "#343f3b" : "#22262a", borderColor: selected ? "#4ecb8c" : "#30343a",
        borderWidth: 1, borderRadius: 12, padding: 12, opacity: disabled ? 0.5 : 1 }}>
      <ThemedText>{title}</ThemedText>
    </Pressable>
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
  const [busy, setBusy] = useState(false)
  const running = useRef(false)
  const [error, setError] = useState("")
  const [className, setClassName] = useState("")
  const [year, setYear] = useState(1)
  const [term, setTerm] = useState(1)
  const [academicYear, setAcademicYear] = useState(() => String(currentAcademicYear()))
  const [showClassForm, setShowClassForm] = useState(false)
  const [packName, setPackName] = useState("")
  const [order, setOrder] = useState("1")
  const [password, setPassword] = useState("")
  const [multipleChoice, setMultipleChoice] = useState("5")
  const [trueFalse, setTrueFalse] = useState("2")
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
    setSelectedPack(pack)
    setQuestionIndex(Math.max(0, data.findIndex((question) => !question.passed)))
    setAnswer(null)
  })

  const reloadPacks = async () => setPacks(await examsApi.packs(userId, selectedClass.id, manage))
  const reloadQuestions = async () => {
    setQuestions(await examsApi.questions(userId, selectedPack.id, manage))
    setReviewDirty(false)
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
  const submitAnswer = (choiceIndex) => run(async () => {
    const result = await examsApi.answer(userId, questions[questionIndex].id, choiceIndex)
    setAnswer(result)
    if (result.correct) {
      setQuestions((current) => current.map((item, index) => index === questionIndex ? { ...item, passed: true } : item))
    }
  })

  const startGeneration = () => confirmAction(t("examGenerateWarning"), () => run(async () => {
    await generateExamQuestions(userId, selectedPack.id, password, {
      multipleChoice: Number(multipleChoice), trueFalse: Number(trueFalse),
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

  return (
    <View style={{ flex: 1 }}>
      <GradientBackground />
      <SafeAreaView style={{ flex: 1 }} edges={["top"]}>
        <ScrollView contentContainerStyle={{ padding: 24, paddingBottom: BottomTabGap, gap: 16, width: "100%", maxWidth: 800, alignSelf: "center" }}>
          <View style={{ ...row, justifyContent: "space-between" }}>
            <ThemedText type="subtitle">{t("exams")}</ThemedText>
            {canManage && !selectedClass && <Button title={t(manage ? "examStudy" : "examManage")} disabled={busy}
              onPress={() => {
                classesRequest.current += 1
                setClassesLoaded(false)
                setError("")
                setShowClassForm(false)
                setAcademicYear(String(currentAcademicYear()))
                setManage(!manage)
              }} />}
          </View>
          {(selectedClass || selectedPack) && <Button title={t("examBack")} disabled={busy} onPress={() => {
            const goBack = () => {
              setError("")
              if (selectedPack) { setSelectedPack(null); setReviewDirty(false); void run(reloadPacks) }
              else setSelectedClass(null)
            }
            if (reviewDirty) confirmAction(t("examDiscardChanges"), goBack, t)
            else goBack()
          }} />}
          {error ? <ThemedText style={{ color: "#ef8d99" }}>{error}</ThemedText> : null}
          {busy && <ActivityIndicator color="#f2f0ea" />}

          {!selectedClass && <>
            {classesLoading ? <View style={row}><ActivityIndicator color="#f2f0ea" /><ThemedText>{t("loading")}</ThemedText></View> : null}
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
                <ThemedText style={{ color: "#ef8d99" }}>{t("examBackendUpdateRequired")}</ThemedText>}
              {(!manage || selectedProgram) && <>
                <View style={{ ...row, justifyContent: "space-between" }}>
                  <ThemedText type="smallBold">{t("examClasses")}</ThemedText>
                  {manage && !showClassForm && <Button title={t("examAddClass")} disabled={busy}
                    onPress={() => setShowClassForm(true)} />}
                </View>
                {manage && showClassForm && <View style={card}>
                  <ThemedText type="smallBold">{t("examAddClass")}</ThemedText>
                  <ThemedText type="small" themeColor="textSecondary">{selectedProgram.institution} · {selectedProgram.name}</ThemedText>
                  <ThemedText type="small">{t("examClassName")}</ThemedText>
                  <Field value={className} onChangeText={(value) => { setClassName(value); setError("") }}
                    placeholder={t("examClassName")} maxLength={200} editable={!busy} />
                  <ThemedText type="small">{t("examStudyYear")}</ThemedText>
                  {!validDuration ? <ThemedText style={{ color: "#ef8d99" }}>{t("examInvalidDuration")}</ThemedText> : null}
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
                    <Button title={t("examCreate")} disabled={busy || !canCreateClass} onPress={() => run(async () => {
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
                </View>}
                {visibleClasses.length === 0 && <ThemedText themeColor="textSecondary">{t("examNoClasses")}</ThemedText>}
                {visibleClasses.map((cls) => <Pressable key={cls.id} style={card} disabled={busy}
                  accessibilityRole="button" onPress={() => openClass(cls)}>
                  <View style={{ ...row, justifyContent: "space-between" }}>
                    <ThemedText type="smallBold">{cls.name}</ThemedText>
                    <Ionicons name="chevron-forward" size={20} color="#a5a9ae" />
                  </View>
                  <ThemedText type="small" themeColor="textSecondary">{t("examTerm", { year: cls.year, term: cls.term })}</ThemedText>
                  <ThemedText type="small" themeColor="textSecondary">{t(cls.active ? "examActive" : "examInactive")}</ThemedText>
                  {cls.academic_year_start != null && <ThemedText type="small" themeColor="textSecondary">
                    {cls.academic_year_start}–{cls.academic_year_start + 1}
                  </ThemedText>}
                  {!manage && <>
                    <ThemedText type="small" themeColor="textSecondary">{t("examProgress", { passed: cls.passed, total: cls.total })}</ThemedText>
                    <View accessibilityRole="progressbar" accessibilityLabel={t("examProgress", { passed: cls.passed, total: cls.total })}
                      accessibilityValue={{ min: 0, max: cls.total || 1, now: cls.passed }}
                      style={{ height: 6, backgroundColor: "#34383c", borderRadius: 3 }}>
                      <View style={{ height: 6, width: `${cls.total ? (100 * cls.passed) / cls.total : 0}%`, backgroundColor: "#4ecb8c", borderRadius: 3 }} />
                    </View>
                  </>}
                </Pressable>)}
              </>}
            </>}
          </>}

          {selectedClass && !selectedPack && <>
            <ThemedText type="subtitle">{selectedClass.name}</ThemedText>
            <ThemedText type="small">{t("examTerm", { year: selectedClass.year, term: selectedClass.term })}</ThemedText>
            {manage && selectedProgram?.academic_year_supported && <View style={card}>
              <ThemedText type="smallBold">{t("examAcademicYear")}</ThemedText>
              <Field value={academicYear} onChangeText={setAcademicYear} label={t("examAcademicYear")}
                placeholder="2026" keyboardType="number-pad" maxLength={4} editable={!busy} />
              <ThemedText type="small" themeColor="textSecondary">{validAcademicYear
                ? `${academicYear}–${Number(academicYear) + 1}` : t("examAcademicYearHelp")}</ThemedText>
              <Button title={t("examSaveAcademicYear")} disabled={busy || !validAcademicYear ||
                Number(academicYear) === selectedClass.academic_year_start} onPress={() => run(async () => {
                  try {
                    const updated = await examsApi.updateClassAcademicYear(userId, selectedClass.id, { academic_year_start: Number(academicYear) })
                    setSelectedClass(updated)
                  } catch (err) {
                    if (err.status === 409) throw new Error(t("examDuplicateClass"))
                    throw err
                  }
                })} />
            </View>}
            {packs.length === 0 && <ThemedText>{t("examNoPacks")}</ThemedText>}
            {packs.map((pack) => <Pressable key={pack.id} style={card} onPress={() => openPack(pack)}>
              <ThemedText type="smallBold">{pack.name}</ThemedText>
              <ThemedText type="small" themeColor="textSecondary">
                {manage ? t(pack.published ? "examPublished" : "examDraft") : t("examProgress", { passed: pack.passed, total: pack.total })}
              </ThemedText>
              {!manage && <View style={{ height: 6, backgroundColor: "#34383c", borderRadius: 3 }}>
                <View style={{ height: 6, width: `${pack.total ? (100 * pack.passed) / pack.total : 0}%`, backgroundColor: "#4ecb8c", borderRadius: 3 }} />
              </View>}
            </Pressable>)}
            {manage && <View style={card}>
              <ThemedText type="smallBold">{t("examAddPack")}</ThemedText>
              <Field value={packName} onChangeText={setPackName} placeholder={t("examPackName")} />
              <Field value={order} onChangeText={setOrder} placeholder={t("examWeekOrder")} keyboardType="number-pad" />
              <Button title={t("examCreate")} disabled={busy || !packName.trim()} onPress={() => run(async () => {
                await examsApi.createPack(userId, selectedClass.id, { name: packName, sort_order: Number(order) })
                setPackName("")
                await reloadPacks()
              })} />
            </View>}
            {manage && <View style={card}>
              <ThemedText type="small" themeColor="textSecondary">{t("examDeleteClass")}</ThemedText>
              <Button danger title={t("examDeleteClassButton")} disabled={busy} onPress={() => confirmAction(t("examDeleteClass"), () => run(async () => {
                await examsApi.deleteClass(userId, selectedClass.id)
                setSelectedClass(null)
              }), t)} />
            </View>}
          </>}

          {selectedPack && manage && <>
            <ThemedText type="subtitle">{selectedPack.name}</ThemedText>
            <ThemedText>{t(selectedPack.published ? "examPublished" : "examDraft")}</ThemedText>
            {!selectedPack.published && <View style={card}>
              <ThemedText type="smallBold">{t("examGenerate")}</ThemedText>
              <ThemedText type="small">{t("examFilesHelp")}</ThemedText>
              <Button title={t("examPickFiles")} onPress={() => run(async () => {
                const result = await DocumentPicker.getDocumentAsync({ multiple: true, copyToCacheDirectory: true })
                if (!result.canceled) setFiles(result.assets)
              })} />
              {files.map((file, index) => <ThemedText type="small" key={`${file.name}-${index}`}>{file.name}</ThemedText>)}
              <Field value={password} onChangeText={setPassword} placeholder={t("examPassword")} secureTextEntry />
              <Field value={multipleChoice} onChangeText={setMultipleChoice} placeholder={t("examMultipleChoice")} keyboardType="number-pad" />
              <Field value={trueFalse} onChangeText={setTrueFalse} placeholder={t("examTrueFalse")} keyboardType="number-pad" />
              <Button title={t("examGenerate")} disabled={busy || !password || !files.length || files.length > 5} onPress={startGeneration} />
            </View>}
            <ThemedText type="smallBold">{t("examReview")}</ThemedText>
            {!selectedPack.published && <ThemedText type="small">{t("examReviewHint")}</ThemedText>}
            {questions.length === 0 && <ThemedText>{t("examNoQuestions")}</ThemedText>}
            {questions.map((question, index) => <View style={card} key={question.id}>
              <ThemedText type="small">{question.kind} · {question.difficulty}</ThemedText>
              <View style={row}>
                {["easy", "medium", "hard"].map((difficulty) => <Button key={difficulty}
                  title={`${question.difficulty === difficulty ? "✓ " : ""}${t(`exam${difficulty[0].toUpperCase()}${difficulty.slice(1)}`)}`}
                  disabled={selectedPack.published} onPress={() => updateQuestion(index, "difficulty", difficulty)} />)}
              </View>
              <Field value={question.prompt} onChangeText={(value) => updateQuestion(index, "prompt", value)} placeholder={t("examPrompt")} multiline editable={!selectedPack.published} />
              {question.choices.map((choice, choiceIndex) => <View key={choiceIndex} style={row}>
                <Button title={question.correct_index === choiceIndex ? "✓" : "○"} disabled={selectedPack.published}
                  onPress={() => updateQuestion(index, "correct_index", choiceIndex)} />
                <View style={{ flex: 1 }}><Field value={choice} onChangeText={(value) => updateChoice(index, choiceIndex, value)}
                  placeholder={t("examCorrectChoice")} multiline editable={!selectedPack.published} /></View>
              </View>)}
              <Field value={question.explanation} onChangeText={(value) => updateQuestion(index, "explanation", value)} placeholder={t("examExplanation")} multiline editable={!selectedPack.published} />
            </View>)}
            {!selectedPack.published && questions.length > 0 && <Button title={t("examSaveQuestions")} disabled={busy} onPress={() => run(async () => {
              await examsApi.replaceQuestions(userId, selectedPack.id, questions.map(({ id, prompt, kind, difficulty, choices, correct_index, explanation }) =>
                ({ id, prompt, kind, difficulty, choices, correct_index, explanation })))
              await reloadQuestions()
            })} />}
            <Button title={t(selectedPack.published ? "examUnpublish" : "examPublish")} disabled={busy || !questions.length || reviewDirty} onPress={() => run(async () => {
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
            <ThemedText type="subtitle">{selectedPack.name}</ThemedText>
            {complete && <View style={{ ...card, alignItems: "center", borderColor: "#4ecb8c" }}>
              <Ionicons name="trophy" size={60} color="#efc663" />
              <ThemedText type="subtitle">{t("examComplete")}</ThemedText>
              <ThemedText>{t("examCompleteHint")}</ThemedText>
            </View>}
            {!selectedQuestion ? <ThemedText>{t("examNoQuestions")}</ThemedText> : <View style={card}>
              <ThemedText type="small">{questionIndex + 1} / {questions.length} · {selectedQuestion.difficulty}</ThemedText>
              <ThemedText type="smallBold">{selectedQuestion.prompt}</ThemedText>
              {selectedQuestion.choices.map((choice, index) =>
                <Button key={index} title={choice} disabled={busy || !!answer} onPress={() => submitAnswer(index)} />)}
              {answer && <>
                <ThemedText style={{ color: answer.correct ? "#4ecb8c" : "#ef8d99" }}>
                  {t(answer.correct ? "examCorrect" : "examIncorrect")}
                </ThemedText>
                <ThemedText>{answer.explanation}</ThemedText>
                <Button title={t(answer.correct ? "examContinue" : "examTryAgain")} onPress={() => {
                  if (answer.correct && questionIndex < questions.length - 1) setQuestionIndex(questionIndex + 1)
                  setAnswer(null)
                }} />
              </>}
              <View style={row}>
                {questions.map((question, index) => <Button key={question.id}
                  title={`${question.passed ? "✓" : ""}${index + 1}`}
                  onPress={() => { setQuestionIndex(index); setAnswer(null) }} />)}
              </View>
            </View>}
          </>}
        </ScrollView>
      </SafeAreaView>
    </View>
  )
}
