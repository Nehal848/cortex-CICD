<#
.SYNOPSIS
Deploys Cortex CI/CD manifests to the local Kubernetes cluster.
.DESCRIPTION
This script applies the RBAC roles and Deployments for Cortex in Minikube/Docker Desktop.
#>

$ErrorActionPreference = "Stop"

Write-Host "Applying Cortex CI/CD Kubernetes manifests..." -ForegroundColor Cyan

# Check if kubectl is installed
if (!(Get-Command "kubectl" -ErrorAction SilentlyContinue)) {
    Write-Host "Error: kubectl is not installed or not in PATH." -ForegroundColor Red
    exit 1
}

# Apply Namespace first
Write-Host "Applying Namespace..." -ForegroundColor Yellow
kubectl apply -f ..\kubernetes\namespace.yaml

# Apply RBAC (so the Cortex healer has scoped permissions in cortex-system)
Write-Host "Applying RBAC..." -ForegroundColor Yellow
kubectl apply -f ..\kubernetes\healing-rbac.yaml

# Apply Deployment, Service, HPA, and Ingress
Write-Host "Applying Deployment, Service, HPA, and Ingress..." -ForegroundColor Yellow
kubectl apply -f ..\kubernetes\deployment.yaml
kubectl apply -f ..\kubernetes\service.yaml
kubectl apply -f ..\kubernetes\hpa.yaml
kubectl apply -f ..\kubernetes\ingress.yaml

Write-Host "Deployment successful! Checking status:" -ForegroundColor Green
kubectl get pods -n cortex-system
