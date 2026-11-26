import { useSyncExternalStore } from "react";

let cached: boolean | undefined;

function detect(): boolean {
    try {
        const canvas = document.createElement("canvas");
        return Boolean(canvas.getContext("webgl2") ?? canvas.getContext("webgl"));
    } catch {
        return false;
    }
}

const subscribe = () => () => { };
const getSnapshot = () => (cached ??= detect());
const getServerSnapshot = () => false;

export function useWebGLSupport(): boolean {
    return useSyncExternalStore(subscribe, getSnapshot, getServerSnapshot);
}