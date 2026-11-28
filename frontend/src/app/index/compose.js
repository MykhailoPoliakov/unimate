import AsyncStorage from "@react-native-async-storage/async-storage"
import { Stack, useRouter } from "expo-router"
import { useHeaderHeight } from "expo-router/react-navigation"
import { useEffect, useState } from "react"
import {
  Alert,
  KeyboardAvoidingView,
  Platform,
  Pressable,
  ScrollView,
  TextInput,
} from "react-native"

import { DEFAULT_LINK_COLOR, linksStorageKey } from "@/components/button-modal"
import { ThemedText } from "@/components/themed-text"
import { ThemedView } from "@/components/themed-view"
import { useI18n } from "@/hooks/use-i18n"
import { useProfile } from "@/hooks/use-profile"
import { useTheme } from "@/hooks/use-theme"
import { previewButton } from "@/lib/api"
import { getLinkDraft } from "@/lib/nav-draft"
import { isValidHttpUrl, normalizeUrl } from "@/lib/social-service"
import { GradientBackground } from "@/components/gradient-background"

export default function LinkComposeScreen() {
  const theme = useTheme()
  const headerHeight = useHeaderHeight()
  const { t } = useI18n()
  const router = useRouter()
  const { profile } = useProfile()
  const item = getLinkDraft()
  const [url, setUrl] = useState(item?.url ?? "")
  const [title, setTitle] = useState(item?.title ?? "")
  const [icon, setIcon] = useState(item?.icon ?? null)
  const isEdit = !!item?.id
  const urlLooksValid = isValidHttpUrl(url)
  const normalized = urlLooksValid ? normalizeUrl(url) : ""
  const canSave = urlLooksValid && title.trim().length > 0
  const showUrlError = url.trim().length > 0 && !urlLooksValid

  useEffect(() => {
    if (!urlLooksValid || !profile?.userId) return undefined
    const timer = setTimeout(() => {
      previewButton(profile.userId, normalized)
        .then((preview) => {
          if (preview?.title)
            setTitle((current) => current.trim() || preview.title)
          if (preview?.icon) setIcon(preview.icon)
        })
        .catch(() => {})
    }, 700)
    return () => clearTimeout(timer)
  }, [normalized, profile?.userId, urlLooksValid])

  const handleSave = async () => {
    if (!canSave || !profile?.userId) return
    const link = {
      ...item,
      id: item?.id ?? `local-${Date.now()}`,
      url: normalized,
      icon,
      color: item?.color ?? DEFAULT_LINK_COLOR,
      platform: "custom",
      title: title.trim(),
      description: item?.description ?? null,
      canManage: true,
    }
    try {
      const stored = JSON.parse(
        (await AsyncStorage.getItem(linksStorageKey(profile.userId))) ?? "[]",
      )
      const exists = stored.some((row) => row.id === link.id)
      const next = exists
        ? stored.map((row) => (row.id === link.id ? link : row))
        : [...stored, link]
      await AsyncStorage.setItem(
        linksStorageKey(profile.userId),
        JSON.stringify(next),
      )
      router.back()
    } catch (error) {
      console.error("Could not save link", error)
      Alert.alert(t("couldNotSave"), t("tryAgain"))
    }
  }

  return (
    <ThemedView className="flex-1 bg-transparent">
      <GradientBackground />
      <Stack.Screen
        options={{
          title: isEdit ? t("editService") : t("addService"),
          headerRight: () => (
            <Pressable
              onPress={handleSave}
              disabled={!canSave}
              accessibilityRole="button"
              className="active:opacity-70"
              hitSlop={8}
              style={{ paddingHorizontal: 10 }}
            >
              <ThemedText
                themeColor={canSave ? "primary" : "textSecondary"}
                numberOfLines={1}
                style={{ fontSize: 17, fontWeight: "600" }}
              >
                {t("save")}
              </ThemedText>
            </Pressable>
          ),
        }}
      />
      <KeyboardAvoidingView
        className="flex-1"
        behavior={Platform.OS === "ios" ? "padding" : undefined}
        style={{ paddingTop: headerHeight }}
      >
        <ScrollView
          className="flex-1"
          contentContainerClassName="px-four py-three gap-three pb-bottom-tab-gap"
          contentInsetAdjustmentBehavior="never"
          keyboardShouldPersistTaps="handled"
        >
          <TextInput
            value={url}
            onChangeText={setUrl}
            placeholder="https://"
            placeholderTextColor={theme.textSecondary}
            autoCapitalize="none"
            autoCorrect={false}
            keyboardType="url"
            className="rounded-three px-three py-three text-base font-medium"
            style={{
              backgroundColor: theme.backgroundElement,
              color: theme.text,
            }}
          />
          {showUrlError ? (
            <ThemedText type="small" style={{ color: theme.error }}>
              {t("enterALink")}
            </ThemedText>
          ) : null}
          <TextInput
            value={title}
            onChangeText={setTitle}
            placeholder={t("title")}
            placeholderTextColor={theme.textSecondary}
            className="rounded-three px-three py-three text-base font-medium"
            style={{
              backgroundColor: theme.backgroundElement,
              color: theme.text,
            }}
          />
        </ScrollView>
      </KeyboardAvoidingView>
    </ThemedView>
  )
}
