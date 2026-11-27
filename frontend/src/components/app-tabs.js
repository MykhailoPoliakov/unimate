import Ionicons from "@expo/vector-icons/Ionicons"
import { NativeTabs } from "expo-router/unstable-native-tabs"
import { Platform } from "react-native"

import { Colors } from "@/constants/theme"
import { useI18n } from "@/hooks/use-i18n"

const systemTabBar =
  Platform.OS === "ios" && parseInt(Platform.Version, 10) >= 26

export default function AppTabs() {
  const colors = Colors.dark
  const { t } = useI18n()

  return (
    <NativeTabs
      {...(systemTabBar
        ? {}
        : {
            backgroundColor: colors.background,
            blurEffect: "systemChromeMaterialDark",
          })}
      disableTransparentOnScrollEdge
      minimizeBehavior="never"
      tintColor={colors.text}
      iconColor={{ default: colors.text, selected: colors.text }}
      labelStyle={{ color: colors.text, selected: { color: colors.text } }}
    >
      <NativeTabs.Trigger name="index">
        <NativeTabs.Trigger.Label>{t("home")}</NativeTabs.Trigger.Label>
        <NativeTabs.Trigger.Icon
          sf={{ default: "house", selected: "house.fill" }}
          src={{
            default: (
              <NativeTabs.Trigger.VectorIcon
                family={Ionicons}
                name="home-outline"
              />
            ),
            selected: (
              <NativeTabs.Trigger.VectorIcon family={Ionicons} name="home" />
            ),
          }}
        />
      </NativeTabs.Trigger>

      <NativeTabs.Trigger name="exams">
        <NativeTabs.Trigger.Label>{t("exams")}</NativeTabs.Trigger.Label>
        <NativeTabs.Trigger.Icon
          sf={{ default: "graduationcap", selected: "graduationcap.fill" }}
          src={{
            default: <NativeTabs.Trigger.VectorIcon family={Ionicons} name="school-outline" />,
            selected: <NativeTabs.Trigger.VectorIcon family={Ionicons} name="school" />,
          }}
        />
      </NativeTabs.Trigger>

      <NativeTabs.Trigger name="settings">
        <NativeTabs.Trigger.Label>{t("menu")}</NativeTabs.Trigger.Label>
        <NativeTabs.Trigger.Icon
          sf={{ default: "ellipsis.circle", selected: "ellipsis.circle.fill" }}
          src={{
            default: (
              <NativeTabs.Trigger.VectorIcon
                family={Ionicons}
                name="ellipsis-horizontal-circle-outline"
              />
            ),
            selected: (
              <NativeTabs.Trigger.VectorIcon
                family={Ionicons}
                name="ellipsis-horizontal-circle"
              />
            ),
          }}
        />
      </NativeTabs.Trigger>
    </NativeTabs>
  )
}
