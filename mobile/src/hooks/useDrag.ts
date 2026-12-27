import { useEffect, useRef, useState } from "react";
import { PanResponder, type GestureResponderHandlers } from "react-native";

export interface DragHandlers {
  /** A finger went down, at this spot inside the view. */
  onStart: (x: number, y: number) => void;
  /** How far it has moved since. */
  onMove: (dx: number, dy: number) => void;
  onEnd?: () => void;
}

/**
 * Press-and-drag for a view: spread the result onto it. Once a finger is down
 * nothing takes the drag away, a scrolling page included. Give the view's
 * children `pointerEvents="none"`, so the spot is measured from the view.
 */
export function useDrag(handlers: DragHandlers): GestureResponderHandlers {
  // The responder is made once and reads the current handlers through this.
  const latest = useRef(handlers);
  useEffect(() => {
    latest.current = handlers;
  });

  // Passed to the responder but only read when a finger moves, not in render.
  // eslint-disable-next-line react-hooks/refs
  const [responder] = useState(() =>
    PanResponder.create({
      onStartShouldSetPanResponder: () => true,
      onMoveShouldSetPanResponder: () => true,
      onPanResponderTerminationRequest: () => false,
      onShouldBlockNativeResponder: () => true,
      onPanResponderGrant: ({ nativeEvent }) =>
        latest.current.onStart(nativeEvent.locationX, nativeEvent.locationY),
      onPanResponderMove: (_event, { dx, dy }) => latest.current.onMove(dx, dy),
      onPanResponderRelease: () => latest.current.onEnd?.(),
      onPanResponderTerminate: () => latest.current.onEnd?.(),
    }),
  );
  return responder.panHandlers;
}
