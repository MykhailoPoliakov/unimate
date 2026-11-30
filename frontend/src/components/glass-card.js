import { Platform, Pressable, StyleSheet, View } from "react-native"
import Ionicons from "@expo/vector-icons/Ionicons"

import { useTheme } from "@/hooks/use-theme"

let GlassView = null
let isLiquidGlassAvailable = () => false
try {
  const glass = require("expo-glass-effect")
  GlassView = glass.GlassView
  isLiquidGlassAvailable = glass.isLiquidGlassAvailable ?? (() => false)
} catch {
  GlassView = null
}

export function glassShadow(theme) {
  return {
    shadowColor: theme.shadow,
    shadowOffset: { width: 0, height: 12 },
    shadowOpacity: theme.shadowOpacity,
    shadowRadius: 22,
    elevation: 10,
  }
}

export function GlassCard({
  children,
  style,
  contentClassName,
  solid = false,
}) {
  const theme = useTheme()
  const frame = [
    styles.frame,
    glassShadow(theme),
    {
      borderColor: solid ? theme.border : theme.glassBorder,
      backgroundColor: solid ? theme.backgroundElement : theme.glass,
    },
    style,
  ]

  if (!solid && GlassView && isLiquidGlassAvailable()) {
    return (
      <GlassView
        glassEffectStyle="regular"
        isInteractive
        style={[frame, { backgroundColor: "transparent", overflow: "visible" }]}
      >
        {children}
      </GlassView>
    )
  }

  return (
    <View style={frame} className={contentClassName}>
      {children}
    </View>
  )
}

const styles = StyleSheet.create({
  frame: {
    borderRadius: 20,
    overflow: "hidden",
    borderWidth: StyleSheet.hairlineWidth,
  },
  circle: {
    width: 40,
    height: 40,
    aspectRatio: 1,
    flexGrow: 0,
    flexShrink: 0,
    borderRadius: 20,
    overflow: "hidden",
    alignItems: "center",
    justifyContent: "center",
    borderWidth: StyleSheet.hairlineWidth,
  },
})

export function GlassCircleButton({ onPress, icon, accessibilityLabel, disabled = false }) {
  const theme = useTheme()
  const circle = [
    styles.circle,
    {
      borderColor: theme.glassBorder,
      backgroundColor: theme.glass,
      opacity: disabled ? 0.5 : 1,
    },
  ]
  const glyph = <Ionicons name={icon} size={20} color={theme.text} />

  const button = (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      hitSlop={8}
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel}
      accessibilityState={{ disabled }}
      className="active:opacity-70"
      style={[
        StyleSheet.absoluteFill,
        { alignItems: "center", justifyContent: "center" },
      ]}
    >
      {glyph}
    </Pressable>
  )

  if (GlassView && isLiquidGlassAvailable()) {
    return (
      <View style={circle}>
        <GlassView
          glassEffectStyle="regular"
          isInteractive
          style={[
            StyleSheet.absoluteFill,
            { borderRadius: 20, backgroundColor: "transparent" },
          ]}
        >
          {button}
        </GlassView>
      </View>
    )
  }

  return <View style={circle}>{button}</View>
}

export function GlassButton({
  children,
  onPress,
  disabled = false,
  tint,
  style,
  accessibilityRole = "button",
  accessibilityState,
}) {
  const theme = useTheme()
  const native = GlassView && isLiquidGlassAvailable()
  return (
    <View
      style={[
        {
          borderRadius: 16,
          overflow: "hidden",
          borderWidth: StyleSheet.hairlineWidth,
          borderColor: tint ?? theme.glassBorder,
          backgroundColor: tint ? `${tint}33` : theme.glass,
          opacity: disabled ? 0.5 : 1,
          flexShrink: 1,
        },
        style,
      ]}
    >
      {native && (
        <GlassView
          glassEffectStyle="regular"
          isInteractive
          style={[StyleSheet.absoluteFill, { backgroundColor: "transparent" }]}
        />
      )}
      <Pressable
        onPress={onPress}
        disabled={disabled}
        accessibilityRole={accessibilityRole}
        accessibilityState={{ disabled, ...accessibilityState }}
        aria-checked={accessibilityState?.checked}
        className="active:opacity-70"
        style={{
          paddingHorizontal: 16,
          paddingVertical: 12,
          minHeight: 44,
          justifyContent: "center",
        }}
      >
        {children}
      </Pressable>
    </View>
  )
}

export function GlassBackButton({ onPress }) {
  return (
    <GlassCircleButton
      onPress={onPress}
      icon={Platform.OS === "ios" ? "chevron-back" : "arrow-back"}
      accessibilityLabel="Back"
    />
  )
}
