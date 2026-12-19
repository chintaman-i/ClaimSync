
import { initializeApp } from "firebase/app";
import {
  getAuth,
  GoogleAuthProvider
} from "firebase/auth";

// ClaimSync Firebase configuration
const firebaseConfig = {
  apiKey: "AIzaSyB029sBh23zgFx746FIz81ndqkgxniLzNE",
  authDomain: "claimsync-559bc.firebaseapp.com",
  projectId: "claimsync-559bc",
  storageBucket: "claimsync-559bc.firebasestorage.app",
  messagingSenderId: "714472076566",
  appId: "1:714472076566:web:13781d9300e285373dcc37",
  measurementId: "G-LKZ76TLLWX"
};

// Initialize Firebase
const app = initializeApp(firebaseConfig);

// Initialize Authentication
export const auth = getAuth(app);

// Initialize Google provider
export const googleProvider = new GoogleAuthProvider();

export default app;
