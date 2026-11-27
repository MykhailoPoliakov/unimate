import Ionicons from "@expo/vector-icons/Ionicons"
import { Tabs, TabList, TabTrigger, TabSlot } from "expo-router/ui"
import { Pressable, View } from "react-native"

import { ThemedText } from "./themed-text"
import { ThemedView } from "./themed-view"

import { Colors } from "@/constants/theme"
import { useI18n } from "@/hooks/use-i18n"

export default function AppTabs() {
  const { t } = useI18n()

  return (
    <Tabs>
      <TabSlot style={{ height: "100%" }} />
      <TabList asChild>
        <CustomTabList>
          <TabTrigger name="home" href="/" asChild>
            <TabButton icon="home-outline" selectedIcon="home">
              {t("home")}
            </TabButton>
          </TabTrigger>
          <TabTrigger name="exams" href="/exams" asChild>
            <TabButton
              icon="school-outline"
              selectedIcon="school"
            >
              {t("exams")}
            </TabButton>
          </TabTrigger>
          <TabTrigger name="settings" href="/settings" asChild>
            <TabButton
              icon="ellipsis-horizontal-circle-outline"
              selectedIcon="ellipsis-horizontal-circle"
            >
              {t("menu")}
            </TabButton>
          </TabTrigger>
        </CustomTabList>
      </TabList>
    </Tabs>
  )
}

export function TabButton({
  children,
  icon,
  selectedIcon,
  isFocused,
  ...props
}) {
  const colors = Colors.dark

  return (
    <Pressable {...props} className="active:opacity-70">
      <ThemedView
        type={isFocused ? "backgroundSelected" : "backgroundElement"}
        className="py-one px-three rounded-three flex-row items-center gap-one"
      >
        {icon && (
          <Ionicons
            name={isFocused ? (selectedIcon ?? icon) : icon}
            size={14}
            color={colors.text}
          />
        )}
        <ThemedText type="small" themeColor="text">
          {children}
        </ThemedText>
      </ThemedView>
    </Pressable>
  )
}

export function CustomTabList(props) {
  return (
    <View
      {...props}
      className="absolute bottom-0 w-full p-three justify-center items-center flex-row"
    >
      <ThemedView
        type="backgroundElement"
        className="py-two px-five rounded-five flex-row items-center grow gap-two max-w-content"
      >
        <ThemedText type="smallBold" themeColor="primary" className="mr-auto">
          UniMate
        </ThemedText>

        {props.children}
      </ThemedView>
    </View>
  )
}
