import Ionicons from "@expo/vector-icons/Ionicons"
import * as DocumentPicker from "expo-document-picker"
import { useFocusEffect } from "expo-router"
import { useCallback, useState } from "react"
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

function Button({ title, onPress, disabled, danger }) {
  return (
    <Pressable onPress={onPress} disabled={disabled} accessibilityRole="button"
      style={{ backgroundColor: danger ? "#66353c" : "#343b41", borderRadius: 12, padding: 12, opacity: disabled ? 0.5 : 1 }}>
      <ThemedText>{title}</ThemedText>
    </Pressable>
  )
}

function Field({ value, onChangeText, placeholder, secureTextEntry, keyboardType, multiline, editable = true }) {
  return <TextInput value={value} onChangeText={onChangeText} placeholder={placeholder}
    placeholderTextColor="#a5a9ae" secureTextEntry={secureTextEntry} keyboardType={keyboardType}
    multiline={multiline} editable={editable} style={input} accessibilityLabel={placeholder} />
}

function confirmAction(message, action) {
  if (Platform.OS === "web") {
    if (window.confirm(message)) action()
  } else {
    Alert.alert(message, undefined, [
      { text: "Cancel", style: "cancel" },
      { text: "Continue", style: "destructive", onPress: action },
    ])
  }
}

export default function ExamsScreen() {
  const { t } = useI18n()
  const { profile } = useProfile()
  const userId = profile?.userId
  const canManage = ["admin", "moderator"].includes(profile?.role)
  const [manage, setManage] = useState(false)
  const [classes, setClasses] = useState([])
  const [programs, setPrograms] = useState([])
  const [selectedClass, setSelectedClass] = useState(null)
  const [selectedPack, setSelectedPack] = useState(null)
  const [packs, setPacks] = useState([])
  const [questions, setQuestions] = useState([])
  const [reviewDirty, setReviewDirty] = useState(false)
  const [questionIndex, setQuestionIndex] = useState(0)
  const [answer, setAnswer] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [programId, setProgramId] = useState(null)
  const [className, setClassName] = useState("")
  const [year, setYear] = useState("1")
  const [term, setTerm] = useState("1")
  const [packName, setPackName] = useState("")
  const [order, setOrder] = useState("1")
  const [password, setPassword] = useState("")
  const [multipleChoice, setMultipleChoice] = useState("5")
  const [trueFalse, setTrueFalse] = useState("2")
  const [files, setFiles] = useState([])

  const loadClasses = useCallback(async () => {
    if (!userId) return
    setError("")
    try {
      setClasses(await examsApi.classes(userId, manage))
      if (manage) setPrograms(await examsApi.programs(userId))
    } catch (err) {
      setError(err.message)
    }
  }, [userId, manage])

  useFocusEffect(useCallback(() => {
    if (!selectedClass) void loadClasses()
  }, [loadClasses, selectedClass]))

  const run = async (action) => {
    setBusy(true)
    setError("")
    try {
      await action()
    } catch (err) {
      setError(err.message ?? t("examError"))
    } finally {
      setBusy(false)
    }
  }

  const openClass = (cls) => run(async () => {
    const data = await examsApi.packs(userId, cls.id, manage)
    setPacks(data)
    setSelectedClass(cls)
    setSelectedPack(null)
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
  }))

  const selectedQuestion = questions[questionIndex]
  const complete = questions.length > 0 && questions.every((question) => question.passed)

  return (
    <View style={{ flex: 1 }}>
      <GradientBackground />
      <SafeAreaView style={{ flex: 1 }} edges={["top"]}>
        <ScrollView contentContainerStyle={{ padding: 24, paddingBottom: BottomTabGap, gap: 16, width: "100%", maxWidth: 800, alignSelf: "center" }}>
          <View style={{ ...row, justifyContent: "space-between" }}>
            <ThemedText type="subtitle">{t("exams")}</ThemedText>
            {canManage && !selectedClass && <Button title={t(manage ? "examStudy" : "examManage")} onPress={() => setManage(!manage)} />}
          </View>
          {(selectedClass || selectedPack) && <Button title={t("examBack")} onPress={() => {
            const goBack = () => {
              setError("")
              if (selectedPack) { setSelectedPack(null); setReviewDirty(false); void run(reloadPacks) }
              else { setSelectedClass(null); void loadClasses() }
            }
            if (reviewDirty) confirmAction(t("examDiscardChanges"), goBack)
            else goBack()
          }} />}
          {error ? <ThemedText style={{ color: "#ef8d99" }}>{error}</ThemedText> : null}
          {busy && <ActivityIndicator color="#f2f0ea" />}

          {!selectedClass && <>
            <ThemedText type="small">{manage ? t("examAllPrograms") : t("examClasses")}</ThemedText>
            {classes.length === 0 && <ThemedText>{t("examNoClasses")}</ThemedText>}
            {classes.map((cls) => <Pressable key={cls.id} style={card} onPress={() => openClass(cls)}>
              <ThemedText type="smallBold">{cls.name}</ThemedText>
              <ThemedText type="small" themeColor="textSecondary">{t("examTerm", { year: cls.year, term: cls.term })}</ThemedText>
              {manage && <ThemedText type="small">{programs.find((p) => p.id === cls.program_id)?.name}</ThemedText>}
            </Pressable>)}
            {manage && <View style={card}>
              <ThemedText type="smallBold">{t("examAddClass")}</ThemedText>
              <ThemedText type="small">{t("examSelectProgram")}</ThemedText>
              <View style={row}>{programs.map((program) => <Button key={program.id}
                title={`${program.id === programId ? "✓ " : ""}${program.institution} · ${program.name}`}
                onPress={() => setProgramId(program.id)} />)}</View>
              <Field value={className} onChangeText={setClassName} placeholder={t("examClassName")} />
              <Field value={year} onChangeText={setYear} placeholder={t("examYear")} keyboardType="number-pad" />
              <Field value={term} onChangeText={setTerm} placeholder={t("examTermLabel")} keyboardType="number-pad" />
              <Button title={t("examCreate")} disabled={busy || !programId || !className.trim()} onPress={() => run(async () => {
                await examsApi.createClass(userId, { program_id: programId, name: className, year: Number(year), term: Number(term) })
                setClassName("")
                await loadClasses()
              })} />
            </View>}
          </>}

          {selectedClass && !selectedPack && <>
            <ThemedText type="subtitle">{selectedClass.name}</ThemedText>
            <ThemedText type="small">{t("examTerm", { year: selectedClass.year, term: selectedClass.term })}</ThemedText>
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
              <Button danger title={t("delete")} onPress={() => confirmAction(t("examDeleteClass"), () => run(async () => {
                await examsApi.deleteClass(userId, selectedClass.id)
                setSelectedClass(null)
                await loadClasses()
              }))} />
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
            }))} />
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
