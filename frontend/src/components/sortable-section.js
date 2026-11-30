import { useCallback, useEffect, useMemo, useRef } from 'react';
import { View } from 'react-native';
import { Gesture, GestureDetector } from 'react-native-gesture-handler';
import Animated, { runOnJS, useAnimatedStyle, useSharedValue } from 'react-native-reanimated';

import { listEnter } from '@/components/motion';

const HOLD_MS = 240;
const MENU_MS = 500;
const DRAG_WINDOW_MS = 800;
const GAP = 8;
const MOVE_PX = 8;

function moveItem(items, from, to) {
  const next = [...items];
  const [item] = next.splice(from, 1);
  next.splice(to, 0, item);
  return next;
}

export function SortableSection({ items, onReorder, onHold, renderItem, enabled, rowBackgroundColor, animateOnMount = true }) {
  const itemsRef = useRef(items);
  itemsRef.current = items;
  const dragY = useSharedValue(0);
  const origins = useSharedValue({});

  const handleHold = useCallback(
    (index) => {
      dragY.value = 0;
      const item = itemsRef.current[index];
      if (item) onHold?.(item);
    },
    [dragY, onHold]
  );

  const handleRelease = useCallback(
    (itemId, translationY, didDrag) => {
      const list = itemsRef.current;
      const from = list.findIndex((item) => item.id === itemId);
      const item = list[from];
      const pitch = (origins.value[item?.id] ?? 96) + GAP;
      const to = Math.max(0, Math.min(list.length - 1, from + Math.round(translationY / pitch)));
      if (didDrag && item && from !== to) onReorder(moveItem(list, from, to));
    },
    [onReorder, origins]
  );

  return (
    <View>
      {items.map((item, index) => (
        <SortableRow
          key={item.id}
          index={index}
          itemId={item.id}
          origins={origins}
          dragY={dragY}
          rowBackgroundColor={rowBackgroundColor}
          animateOnMount={animateOnMount}
          enabled={enabled}
          hasHoldAction={!!onHold}
          onHold={handleHold}
          onRelease={handleRelease}>
          {renderItem(item, index)}
        </SortableRow>
      ))}
    </View>
  );
}

function SortableRow({ index, itemId, origins, dragY, rowBackgroundColor, animateOnMount, enabled, hasHoldAction, onHold, onRelease, children }) {
  const dragging = useSharedValue(false);
  const menuShown = useSharedValue(false);
  const dragStyle = useAnimatedStyle(() => ({
    transform: [{ translateY: dragging.value ? dragY.value : 0 }],
    zIndex: dragging.value ? 30 : 0,
  }));
  const indexRef = useRef(index);
  indexRef.current = index;
  const onHoldRef = useRef(onHold);
  onHoldRef.current = onHold;
  const onReleaseRef = useRef(onRelease);
  onReleaseRef.current = onRelease;
  const menuTimer = useRef(null);

  const clearMenuTimer = useCallback(() => {
    if (menuTimer.current) {
      clearTimeout(menuTimer.current);
      menuTimer.current = null;
    }
  }, []);
  useEffect(() => clearMenuTimer, [clearMenuTimer]);

  const hold = useCallback(() => {
    onHoldRef.current(indexRef.current);
  }, []);

  const release = useCallback((translationY, didDrag) => {
    onReleaseRef.current(itemId, translationY, didDrag);
  }, [itemId]);

  const armMenu = useCallback(() => {
    clearMenuTimer();
    menuTimer.current = setTimeout(() => {
      menuTimer.current = null;
      if (dragging.value) return;
      menuShown.value = true;
      hold();
    }, DRAG_WINDOW_MS);
  }, [clearMenuTimer, dragging, hold, menuShown]);

  const gesture = useMemo(() => {
    const menu = Gesture.LongPress()
      .minDuration(MENU_MS)
      .maxDistance(MOVE_PX)
      .cancelsTouchesInView(true)
      .onStart(() => {
        runOnJS(hold)();
      });

    if (!enabled) return menu.enabled(hasHoldAction);

    const drag = Gesture.Pan()
      .maxPointers(1)
      .activateAfterLongPress(HOLD_MS)
      .cancelsTouchesInView(true)
      .onStart(() => {
        dragging.value = false;
        menuShown.value = false;
        dragY.value = 0;
        if (hasHoldAction) runOnJS(armMenu)();
      })
      .onUpdate((event) => {
        if (menuShown.value) return;
        if (Math.abs(event.translationY) <= MOVE_PX && !dragging.value) return;
        if (!dragging.value) {
          dragging.value = true;
          runOnJS(clearMenuTimer)();
        }
        dragY.value = event.translationY;
      })
      .onEnd((event, success) => {
        const didDrag = dragging.value && success;
        dragging.value = false;
        dragY.value = 0;
        runOnJS(clearMenuTimer)();
        runOnJS(release)(event.translationY, didDrag);
      })
      .onFinalize(() => {
        if (dragging.value) runOnJS(release)(0, false);
        dragging.value = false;
        dragY.value = 0;
        runOnJS(clearMenuTimer)();
      });

    return drag;
  }, [armMenu, clearMenuTimer, dragY, dragging, enabled, hasHoldAction, hold, menuShown, release]);

  return (
    <GestureDetector gesture={gesture}>
      <Animated.View
        entering={animateOnMount ? listEnter(index) : undefined}
        onLayout={(event) => {
          const { height } = event.nativeEvent.layout;
          origins.value = { ...origins.value, [itemId]: height };
        }}
        style={[{ marginBottom: GAP, backgroundColor: rowBackgroundColor, borderRadius: 20 }, dragStyle]}>
        {children}
      </Animated.View>
    </GestureDetector>
  );
}
