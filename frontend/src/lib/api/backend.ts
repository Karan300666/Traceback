
import "server-only";

import axios, {
    AxiosHeaders,
    type AxiosRequestConfig,
} from "axios";

const BACKEND_URL = process.env.BACKEND_URL;
const BACKEND_INTERNAL_KEY = process.env.BACKEND_INTERNAL_KEY;

export type BackendAuth =
    | { type: "internal" }
    | { type: "bearer"; token: string }
    | { type: "none" };

type BackendRequestConfig = Omit<AxiosRequestConfig, "headers"> & {
    headers?: Record<string, string>;
    auth?: BackendAuth;
};

const backend = axios.create({
    timeout: 15_000,
    headers: {
        Accept: "application/json",
    },
});

export async function backendRequest<T>(
    config: BackendRequestConfig,
): Promise<T> {
    if (!BACKEND_URL) {
        throw new Error("BACKEND_URL is not configured");
    }

    const {
        auth = { type: "none" },
        headers: requestHeaders,
        ...requestConfig
    } = config;

    const headers = new AxiosHeaders();

    for (const [key, value] of Object.entries(requestHeaders ?? {})) {
        headers.set(key, value);
    }

    if (auth.type === "internal") {
        if (!BACKEND_INTERNAL_KEY) {
            throw new Error("BACKEND_INTERNAL_KEY is not configured");
        }

        headers.set("X-Internal-Key", BACKEND_INTERNAL_KEY);
    }

    if (auth.type === "bearer") {
        headers.set("Authorization", `Bearer ${auth.token}`);
    }

    const response = await backend.request<T>({
        ...requestConfig,
        baseURL: BACKEND_URL,
        headers,
    });

    return response.data;
}
