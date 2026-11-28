import { Stack } from "expo-router"

import { useI18n } from "@/hooks/use-i18n"
import { useTheme } from "@/hooks/use-theme"

export default function HomeLayout() {
  const theme = useTheme()
  const { t } = useI18n()

  return (
    <Stack
      screenOptions={{
        headerTintColor: theme.primary,
        headerStyle: { backgroundColor: theme.background },
        headerTitleStyle: { color: theme.text },
        headerBackButtonDisplayMode: "minimal",
        headerShadowVisible: false,
        headerBlurEffect: "none",
        contentStyle: { backgroundColor: theme.background },
      }}
    >
      <Stack.Screen name="index" options={{ headerShown: false }} />
      <Stack.Screen
        name="compose"
        options={{
          headerBackTitle: t("home"),
          headerTransparent: true,
          headerStyle: { backgroundColor: "transparent" },
          headerShadowVisible: false,
        }}
      />
      <Stack.Screen
        name="news/index"
        options={{
          title: t("news"),
          headerBackTitle: t("home"),
          headerTransparent: true,
          headerStyle: { backgroundColor: "transparent" },
        }}
      />
      <Stack.Screen name="news/[id]" options={{ title: t("news"), headerBackTitle: t("news") }} />
      <Stack.Screen name="news/compose" options={{ title: t("news"), headerBackTitle: t("news") }} />
    </Stack>
  )
}
